import unittest
import test_harness as f
import harness


class Recovery(unittest.TestCase):
    def test_tasks(self):
        p = f.Project()
        p.setUp()
        self.addCleanup(p.doCleanups)
        packet = harness.pack(p.base, p.name, "scout")
        base = dict(op="task", task_id="one", input_digest=packet["input_digest"])
        p.commit(dict(base, status="planned", context="a", request=dict(role="scout"), attempt=1))
        p.reject(dict(base, status="validated"))
        p.commit(dict(base, status="dispatched"), dict(base, status="running"))
        receipt = dict(
            context="a", verdict="ok", evidence_files=["map.md"], limitations=[], proposed_events=[]
        )
        p.put("map.md")
        p.commit(dict(base, status="returned", receipt=receipt), dict(base, status="validated"))
        self.assertEqual(harness.plan(p.base, p.name)["pending_tasks"]["one"], "validated")
        done = dict(base, status="committed")
        p.commit(done)
        rev = p.rev
        p.commit(done)
        self.assertEqual(p.rev, rev)

    def test_atomic_recovery(self):
        p = f.Project()
        p.setUp()
        self.addCleanup(p.doCleanups)
        packet = harness.pack(p.base, p.name, "scout")
        task = dict(op="task", task_id="one", input_digest=packet["input_digest"])
        p.commit(dict(task, status="planned", context="a", request=dict(role="scout"), attempt=1))
        p.commit(dict(task, status="dispatched"), dict(task, status="running"))
        proposal = dict(op="note", text="checked")
        receipt = dict(
            context="a",
            verdict="pass",
            evidence_files=["answer.md"],
            limitations=[],
            proposed_events=[proposal],
            seconds=3,
        )
        p.put("answer.md")
        p.reject(dict(task, status="returned", receipt=dict(receipt, tokens=-1)))
        p.commit(dict(task, status="returned", receipt=receipt), dict(task, status="validated"))
        done = dict(task, status="committed")
        p.reject(done)
        p.reject(done, dict(proposal, text="changed"))
        p.commit(done, proposal)
        rev = p.rev
        p.commit(done, proposal)
        self.assertEqual(p.rev, rev)
        usage = harness.plan(p.base, p.name)["reported_usage"]["unclassified"]
        self.assertIsNone(usage["tokens"])
        self.assertEqual(usage["seconds"], 3)

    def test_old_locator_contract(self):
        import copy

        p = f.Project()
        p.setUp()
        self.addCleanup(p.doCleanups)
        p.select()
        p.sources()
        old = dict(op="subgoal", id="G01", title="X", status="verified", evidence="L03@2")
        journal, state, _ = harness.load(p.root)
        harness.apply(state, copy.deepcopy(old), lambda path: None, contract=2)
        event = dict(
            contract=2, time=harness.stamp(), rev=p.rev + 1, action=old, files={}, prev=journal["tip"]
        )
        journal["events"].append(event)
        journal["tip"] = harness.checksum(event)
        (p.root / harness.JOURNAL).write_text(harness.encode(journal))
        (p.root / harness.VIEW).write_text(harness.render(journal, state))
        self.assertTrue(p.read("verify")["ok"])
        with self.assertRaises(ValueError):
            harness.execute(p.base, p.name, "apply", p.rev + 1, [old])
        self.assertEqual(harness.load(p.root)[0]["tip"], journal["tip"])

    def test_metrics_cli(self):
        import subprocess, sys, json

        p = f.Project()
        p.setUp()
        self.addCleanup(p.doCleanups)
        result = subprocess.run(
            [
                sys.executable,
                "-B",
                str(f.ROOT / "tools/harness.py"),
                "--root",
                str(p.base),
                "metrics",
                p.name,
            ],
            capture_output=True,
            check=True,
            text=True,
        )
        report = json.loads(result.stdout)
        self.assertIsNone(report["reported_usage"])
        self.assertEqual(report["quality"]["reviews"], 0)

    def test_stale_after_withdrawal(self):
        p = f.Project()
        p.setUp()
        self.addCleanup(p.doCleanups)
        p.register_source()
        packet = harness.pack(p.base, p.name, "scout")
        task = dict(op="task", task_id=packet["suggested_task_id"], input_digest=packet["input_digest"])
        plan = dict(task, status="planned", context="a", request=dict(role="scout"), attempt=1)
        p.commit(plan)
        rev = p.rev
        p.commit(plan)
        self.assertEqual(p.rev, rev)
        p.commit(dict(task, status="dispatched"))
        p.commit(dict(op="withdraw", id="S01@1", reason="erratum"))
        out = harness.plan(p.base, p.name)
        self.assertEqual(out["resume"][task["task_id"]]["next_status"], "invalid")
        self.assertEqual(out["reported_usage"]["unclassified"]["dispatched"], 1)
        p.reject(dict(task, status="running"))
        p.commit(dict(task, status="invalid", reason="withdrawn"))
