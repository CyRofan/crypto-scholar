import unittest
import test_harness as f
import harness


class Strict(unittest.TestCase):
    def setUp(self):
        self.p = p = f.Project()
        p.setUp()
        self.addCleanup(p.doCleanups)
        p.select()
        p.one_round()
        p.sources()

    def test_commitment_coverage(self):
        p = self.p
        claim = p.claim()
        claim.pop("covers")
        p.commit(claim)
        self.assertFalse(harness.plan(p.base, p.name)["research_gate"]["allowed"])
        p.reject(dict(op="write", claims=[claim["id"]], file="venue.md", target="internal"))
        p.commit(
            dict(
                op="significance",
                target=claim["id"],
                report=f.report("reader"),
                confidence="medium",
                covers=["紧致性"],
            )
        )
        self.assertTrue(harness.plan(p.base, p.name)["research_gate"]["allowed"])

    def test_required_dependency(self):
        p = self.p
        g = dict(op="subgoal", id="G01", title="proof", status="open", depends_on=["S01@1"])
        p.commit(g)
        p.reject(dict(g, depends_on=["L03@2"]))

    def test_disguised_source(self):
        p = self.p
        p.commit(dict(op="register", id="S03@1", file="derived.md", deps=["L03@2"], location="alias"))
        p.put("isolated.md")
        with self.assertRaisesRegex(ValueError, "禁用内容"):
            harness.pack(p.base, p.name, "lemma", target="isolated.md", premises=["S03@1"])

    def test_unavailable_internal_only(self):
        p = self.p
        p.commit(
            p.claim(),
            dict(
                op="significance", target="C01@1", report=f.report("significance"), confidence="medium"
            ),
        )
        failed = dict(
            kind="conference",
            identity="closed",
            track="main",
            stage="submission",
            deadline="2000-01-01T00:00:00+00:00",
            pages=12,
            sections=[],
            anonymous=True,
            rules={},
            **{"class": "article"},
        )
        comparison = dict(
            only="closed", candidates=[dict(policy=failed, scores=[5] * 5, reasons=["x"] * 5)]
        )
        policy = dict(failed, kind="internal", identity="report", rules=dict(fallback="closed"))
        event = dict(
            op="venue_lock",
            version="1",
            claims=["C01@1"],
            policy=policy,
            file="policy.md",
            template="template.md",
            candidates="candidates.md",
            author="selector",
            report=f.report("reader"),
            comparison=comparison,
        )
        p.reject(dict(event, policy=failed))
        p.commit(event)
        self.assertEqual(p.read()["state"]["venue"]["policy"]["kind"], "internal")
        section = dict(
            title="Introduction", pages=2, claims=["C01@1"], required=True, rules=["fallback"]
        )
        outline = dict(
            op="outline",
            version="v1",
            venue="1",
            file="outline.md",
            author="planner",
            analysis="examples.md",
            notation="notation.md",
            sections=[section],
        )
        p.reject(dict(outline, sections=[dict(section, title="Why two precisions?")]))
        p.commit(
            outline,
            dict(op="outline_review", version="v1", report=f.report("outline-reader"), approved=True),
            dict(
                op="write", claims=["C01@1"], venue="1", outline="v1", target="report", file="policy.md"
            ),
        )
        p.manuscript(1)
        for role in f.REFEREES:
            p.commit(dict(op="review", role=role, id="M01@1", report=f.report(role), cleared=True))
        p.commit(
            dict(op="finish", id="M01@1", checks=dict.fromkeys(f.FINAL, True), report=f.report("final"))
        )
        self.assertEqual(p.read()["eligibility"], "internal-only")

    def test_joint_repair(self):
        from workflow import repair_scope

        p = self.p
        part = dict(kind="lemma", scope="local", locator="section 1", error="exact")
        for n in ("L10@1", "L11@1"):
            p.commit(
                dict(
                    op="register",
                    id=n,
                    file=n + ".md",
                    deps=["S01@1"],
                    component=part,
                    verification=f.report("review-" + n),
                    author="author",
                )
            )
        p.reject(dict(p.claim(), components=["L10@1", "L11@1"]))
        p.commit(dict(p.claim(), components=["L10@1", "L11@1"], deps=["L10@1", "L11@1"]))
        preview = repair_scope(p.read()["state"], ["L10@1"])
        self.assertEqual(preview["claims"], ["C01@1"])
        self.assertIn("L11@1", preview["retained"])
        p.commit(dict(op="withdraw", id="L10@1", reason="revision"))
        self.assertEqual(
            preview["affected"],
            sorted(k for k, n in p.read()["state"]["nodes"].items() if n.get("withdrawn")),
        )

    def test_repair_after_review(self):
        p = self.p
        p.commit(
            dict(
                op="register",
                id="X07@1",
                deps=[],
                author="lab",
                raw=["raw.csv"],
                reproduction=f.report("reproducer"),
                file="lab.md",
            ),
            p.claim(),
            dict(op="write", claims=["C01@1"], file="venue.md", target="internal"),
        )
        p.manuscript(1)
        p.commit(
            dict(
                op="review",
                id="M01@1",
                role="correctness",
                cleared=False,
                report=f.report("technical-review"),
            )
        )
        p.reject(dict(op="revise", reason="cannot fix in prose"))
        p.commit(dict(op="withdraw", id="L03@2", reason="scope error"))
        s = p.read()["state"]
        self.assertEqual(s["phase"], "research")
        self.assertIn("withdrawn", s["nodes"]["M01@1"])
        self.assertNotIn("withdrawn", s["nodes"]["X07@1"])
        p.one_round(2)
        p.commit(
            dict(
                op="register",
                id="L03@3",
                deps=["S01@1"],
                author="proof-author",
                verification=f.report("reverify"),
                file="proof-v3.md",
            )
        )
        claim = dict(p.claim(), id="C02@1", deps=["L03@3"], round="R002", file="r2-A.draft.md")
        p.reject(claim)
        claim["novelty"] = dict(claim["novelty"], claim="C02@1", file="audit2.md", context="new-reader")
        p.commit(claim, dict(op="write", claims=["C02@1"], file="new-venue.md", target="internal"))
        p.manuscript(2)
        for role in f.REFEREES:
            p.commit(
                dict(op="review", role=role, id="M01@2", report=f.report("new-" + role), cleared=True)
            )
        p.commit(
            dict(op="finish", id="M01@2", checks=dict.fromkeys(f.FINAL, True), report=f.report("final"))
        )
        self.assertTrue(p.read("verify")["ok"])
        self.assertEqual(p.read()["eligibility"], "internal-only")

    def test_transitive_author(self):
        p = self.p
        p.commit(
            dict(
                op="register",
                id="L05@1",
                deps=["L03@2"],
                file="derived.md",
                author="later",
                verification=f.report("later-review"),
            )
        )
        p.commit(
            dict(p.claim(), deps=["L05@1"]),
            dict(op="write", claims=["C01@1"], file="venue.md", target="internal"),
        )
        p.manuscript(1)
        packet = harness.pack(p.base, p.name, "referee", referee_role="writing")
        self.assertIn("first", packet["excluded_contexts"])
        p.reject(dict(op="review", id="M01@1", role="writing", cleared=True, report=f.report("first")))

    def test_blind_inputs_and_withdrawn_target(self):
        p = self.p
        p.commit(
            p.claim(),
            dict(
                op="register", id="S11@1", kind="review", file="internal.md", location="private", deps=[]
            ),
        )
        for source in (harness.JOURNAL, harness.VIEW):
            (p.root / "alias.txt").write_bytes((p.root / source).read_bytes())
            with self.assertRaisesRegex(ValueError, "禁用内容"):
                harness.pack(p.base, p.name, "lemma", target="alias.txt")
        packet = harness.pack(p.base, p.name, "novelty", target="C01@1")
        self.assertNotIn("internal.md", packet["allowed_files"])
        p.commit(dict(op="withdraw", id="C01@1", reason="correction"))
        for request in [dict(target="C01@1"), dict(round_id="R001", route="A")]:
            with self.assertRaisesRegex(ValueError, "已撤回"):
                harness.pack(p.base, p.name, "novelty", **request)

    def test_outline_source_withdrawal(self):
        p = self.p
        p.register_source("S08@1", "background.md")
        p.commit(
            p.claim(),
            dict(op="significance", target="C01@1", report=f.report("value"), confidence="medium"),
        )
        policy = dict(
            kind="internal",
            identity="report",
            track="research",
            stage="draft",
            deadline="rolling",
            rules=dict(fallback="test"),
            pages=4,
            sections=[],
            anonymous=True,
            **{"class": "article"},
        )
        p.commit(
            dict(
                op="venue_lock",
                version="v",
                claims=["C01@1"],
                policy=policy,
                file="venue.md",
                template="template.md",
                candidates="options.md",
                author="a",
                report=f.report("policy"),
            )
        )
        section = dict(
            title="Introduction",
            claims=["C01@1"],
            pages=1,
            required=True,
            rules=["fallback"],
            references=["S08@1"],
        )
        p.commit(
            dict(
                op="outline",
                version="o",
                venue="v",
                file="outline.md",
                analysis="analysis.md",
                notation="symbols.md",
                author="d",
                sections=[section],
            ),
            dict(op="outline_review", version="o", approved=True, report=f.report("reader")),
            dict(op="write", claims=["C01@1"], target="report", file="venue.md", venue="v", outline="o"),
        )
        self.assertIn("background.md", harness.pack(p.base, p.name, "writer")["allowed_files"])
        p.manuscript(1)
        p.commit(dict(op="withdraw", id="S08@1", reason="retracted"))
        state = p.read()["state"]
        self.assertIn("withdrawn", state["nodes"]["M01@1"])
        self.assertNotIn("withdrawn", state["nodes"]["C01@1"])
        self.assertNotIn("approval", state)
        self.assertEqual(state["phase"], "research")

    def test_no_script_before_authorization(self):
        from unittest.mock import patch

        p = self.p
        (p.root / "run.py").write_text("print(0)")
        p.put("input.txt")
        p.put("expected.txt")
        exp = dict(
            script="run.py",
            input="input.txt",
            output="expected.txt",
            environment="py",
            seed="0",
            tolerance=0,
        )
        p.commit(
            dict(
                op="register",
                id="X01@1",
                file="lab.md",
                deps=[],
                author="tester",
                raw=["expected.txt"],
                experiment=exp,
                reproduction=f.report("reproducer"),
            ),
            dict(op="pause", reason="stop"),
        )
        with patch("harness.run_experiment") as runner:
            with self.assertRaisesRegex(ValueError, "当前阶段"):
                harness.execute(
                    p.base,
                    p.name,
                    "apply",
                    p.rev,
                    [dict(op="rerun", id="X01@1")],
                    approved=[harness.digest(p.root / "run.py")],
                )
            runner.assert_not_called()

    def test_returned_review_binding(self):
        p = self.p
        p.commit(p.claim(), dict(op="write", claims=["C01@1"], file="v.md", target="report"))
        p.manuscript(1)
        request = dict(role="referee", target="M01@1", referee_role="correctness")
        packet = harness.pack(p.base, p.name, **request)
        task = dict(op="task", task_id="blind", input_digest=packet["input_digest"])
        p.commit(
            dict(task, status="planned", request=request, context="r", attempt=1),
            dict(task, status="dispatched"),
            dict(task, status="running"),
        )
        p.put("r.md")
        proposal = dict(op="review", id="M01@1", role="correctness", report=f.report("r"), cleared=True)
        receipt = dict(
            context="r",
            verdict="pass",
            evidence_files=["r.md"],
            limitations=[],
            proposed_events=[proposal],
        )
        for wrong in [dict(proposal, id="M02@1"), dict(proposal, role="writing")]:
            with self.assertRaisesRegex(ValueError, "派发"):
                harness.execute(
                    p.base,
                    p.name,
                    "apply",
                    p.rev,
                    [dict(task, status="returned", receipt=dict(receipt, proposed_events=[wrong]))],
                )
        p.commit(dict(task, status="returned", receipt=receipt))
