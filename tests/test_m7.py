import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import harness
import test_workflow_and_harness as fixtures


class Quality(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root, plan = fixtures.TestWorkflowAndHarness()._bootstrap_research(self.base)
        self.rev = plan["rev"]

    def apply(self, *actions):
        result = harness.execute(self.base, "demo", "apply", at=self.rev, actions=list(actions), with_plan=True)
        self.rev = result["rev"]
        return result

    def cli(self, command):
        with mock.patch.object(sys, "argv", ["harness", "--root", str(self.base), command, "demo"]):
            return harness.main()

    def test_scope(self):
        scope = dict(parameters={"size":[2,8]}, quantifiers={"n":"forall"}, symbols={"n":"length"},
                     exceptions=["empty"], sources=["S01@1"])
        cc = dict(model="rom", assumptions=["A"], security_notion="test", bound_type="asymptotic")
        for i in (1, 2):
            fixtures._write(self.root, f"proofs/l{i}.md", f"lemma {i}")
            fixtures._write(self.root, f"reviews/l{i}.md", f"report {i}")
        def lemma(i, deps):
            return dict(op="register", id=f"L0{i}@1", deps=deps, author="author",
                        file=f"proofs/l{i}.md", crypto_contract=cc, applicability=scope,
                        verification=dict(file=f"reviews/l{i}.md", independent=True, context=f"v{i}"))
        self.apply(lemma(1, ["S01@1"]))
        second = lemma(2, ["L01@1"])
        for bad in (dict(parameters={"size":[1,8]}), dict(quantifiers={"n":"exists"}),
                    dict(symbols={"n":"time"}), dict(exceptions=[]), dict(sources=[])):
            with self.assertRaises(ValueError):
                self.apply(dict(second, applicability=dict(scope, **bad)))
        self.apply(dict(second, applicability=dict(scope, parameters={"size":[3,7]})))
        result = self.cli("audit-assumptions")
        self.assertTrue(result["ok"])
        self.assertEqual(len(result["registry"]), 2)
        self.assertTrue(self.cli("verify")["ok"])

    def test_experiment(self):
        import json
        from crypto_checks.experiment_audit import compare_samples, validate_config, validate_protocol
        env = dict(cpu="test", compiler="python", threads=1)
        controls = dict(measurement="wall_clock", unit="ms", metric="elapsed", environment=env,
                        repetitions=3, warmup=1)
        exp = dict(**controls, script="run.py", input="data.txt", output="result.txt", seed="1",
                   tolerance="0.1", aggregation="median", baseline_config="config.json")
        def variant(name, x, y):
            return dict(name=name, controls=controls, parameters=dict(x=x, y=y))
        config = dict(baseline=variant("base", 0, 0), candidate=variant("new", 1, 1),
                      ablations=[variant("mid", 1, 0)])
        names = validate_config(exp, config)
        for bad in (dict(config, ablations=[]), dict(config, candidate=dict(config["candidate"],
                    controls=dict(controls, unit="ns")))):
            with self.assertRaises(ValueError):
                validate_config(exp, bad)
        for bad in (dict(exp, repetitions=1), dict(exp, unit="calls"), dict(exp, aggregation="max")):
            with self.assertRaises(ValueError):
                validate_protocol(bad)
        expected = "base=10 mid=9 new=8\n"*3
        for item, ok in [("new=8.1", True), ("new=8.2", False), ("mid=8", False)]:
            actual = expected.replace("new=8", item)
            self.assertEqual(compare_samples(actual.encode(), expected.encode(), exp, names)["match"], ok)
        self.assertFalse(compare_samples(b"bad", expected.encode(), exp, names)["match"])
        for path, data in (("data.txt","fixture"), ("config.json",json.dumps(config)), ("result.txt",expected),
                           ("run.py","print('base=10 mid=9 new=8.05\\n'*3,end='')"),
                           ("x.md","results"), ("rep.md","replication")):
            fixtures._write(self.root, path, data)
        event = dict(op="register", id="X01@1", deps=[], file="x.md", author="tester",
                     raw=["result.txt"], experiment=exp,
                     reproduction=dict(file="rep.md", context="independent", independent=True))
        with self.assertRaises(ValueError):
            self.apply(dict(event, experiment=dict(exp, repetitions=4)))
        self.apply(event)
        result = self.cli("audit-experiments")
        self.assertEqual(result["reports"]["X01@1"]["aggregates"]["new"], "8")
        digest = harness.digest(self.root/"run.py")
        rerun = harness.execute(self.base, "demo", "apply", at=self.rev, approved=[digest],
                                actions=[dict(op="rerun", id="X01@1")])
        self.assertTrue(rerun["rerun"]["ok"])
        self.assertEqual(rerun["rerun"]["comparison"]["mode"], "median")
        self.assertIn("config.json", harness.pack(self.base, "demo", "reproducer", target="X01@1")["inputs"])
        fixtures._write(self.root, "config.json", "{}")
        self.assertFalse(self.cli("verify")["ok"])

    def test_failure_review(self):
        def start(i, **extra):
            return dict(op="begin", routes={"A":f"C01@{i}", "B":f"C02@{i}"},
                        diagnosis="d", test="t", **extra)

        for i in range(1,4):
            if i == 3:
                with self.assertRaisesRegex(ValueError, "实质区别"):
                    self.apply(start(i))
            prefix = f"rounds/R00{i}"
            for part in ("A","B","record"):
                fixtures._write(self.root, f"{prefix}/{part}.md", f"{i} {part}")
            steps = [dict(op="step", step=f"{r}.draft", file=f"{prefix}/{r}.md",
                          context=f"{r}{i}", status="dead_end") for r in "AB"]
            failures = [dict(category="same-condition", routes=[r], evidence=f"{prefix}/record.md",
                             reopen_condition="independent evidence") for r in "AB"]
            begin = start(i, differences={"F001":"new comparison"}) if i == 3 else start(i)
            plan = self.apply(begin, *steps, dict(op="close", progress=False,
                              file=f"{prefix}/record.md", failures=failures))
        self.assertEqual(plan["stage"], "failure_review")
        self.assertEqual(len(plan["tasks"]), 1)
        packet = harness.pack(self.base, "demo", "failure-reviewer", target="F001")
        self.assertEqual(len(packet["inputs"]), 3)
        self.assertIn("A1", packet["excluded_contexts"])
        with self.assertRaisesRegex(ValueError, "暂停"):
            self.apply(start(4))
        fixtures._write(self.root, "reviews/check.md", "check")
        fixtures._write(self.root, "reviews/basis.md", "basis")
        report = dict(file="reviews/check.md", context="A1", independent=True)
        review = dict(op="failure_review", id="F001", decision="resume", rationale="condition met",
                      report=report, evidence="reviews/basis.md")
        with self.assertRaises(ValueError):
            self.apply(review)
        hold = dict(review, decision="hold", report=dict(report, context="hold-reviewer"))
        del hold["evidence"]
        self.apply(hold)
        with self.assertRaises(ValueError):
            self.apply(start(4))
        fixtures._write(self.root, "reviews/resume.md", "resume")
        report.update(context="independent", file="reviews/resume.md")
        with self.assertRaises(ValueError):
            self.apply(dict(review, evidence="rounds/R001/record.md"))
        self.apply(review, start(4))
        state = self.cli("status")["state"]
        self.assertEqual(state["failures"]["F001"]["repeat_count"], 3)
        self.assertEqual(state["failure_ledger"]["same-condition"], 3)
        self.assertEqual(state["used"], 4)
        self.assertTrue(self.cli("verify")["ok"])

    def test_hold_only_blocks_failed_route(self):
        for i in range(1, 4):
            prefix = f"rounds/R00{i}"
            fixtures._write(self.root, prefix+"/a.md", "failure")
            fixtures._write(self.root, prefix+"/summary.md", f"failed {i}")
            begin = dict(op="begin", routes={"A":f"C01@{i}"}, diagnosis="d", test="t")
            if i == 3:
                begin["differences"] = {"F001":"different evidence"}
            draft = dict(op="step", step="A.draft", context=f"author{i}", file=prefix+"/a.md", status="dead_end")
            close = dict(op="close", file=prefix+"/summary.md", progress=True)
            with self.assertRaisesRegex(ValueError, "缺失败路线"):
                self.apply(begin, draft, close)
            self.apply(begin, draft, dict(close, failure_modes=["blocked"]))
        fixtures._write(self.root, "reviews/hold.md", "hold decision")
        response = self.apply(dict(op="failure_review", id="F001", decision="hold", rationale="still blocked",
                                   report=dict(file="reviews/hold.md", context="reviewer", independent=True)))
        self.assertNotIn("A", response["suggested_routes"])
        self.apply(dict(op="begin", routes={"B":"C02@1"}))
        self.assertTrue(self.cli("verify")["ok"])

    def test_assumption_history(self):
        from crypto_checks.assumption_registry import audit_assumptions
        base = dict(model="rom", assumptions=["A"], security_notion="test", bound_type="asymptotic")
        nodes = {"L01@1":dict(deps=[], crypto_contract=base),
                 "L01@2":dict(deps=[], crypto_contract=dict(base, assumptions=["B"])),
                 "C01@1":dict(deps=["L01@1"])}
        result = audit_assumptions(nodes)
        self.assertFalse(result["ok"])
        self.assertEqual(result["registry"]["L01@2"]["changes"], ["crypto_contract"])
        self.assertIn("不得省略", str(result["issues"]))
