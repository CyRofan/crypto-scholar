import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import publication


class Reliability(unittest.TestCase):
    def test_semantic_diff(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for old, new in [
                ("We assume trusted setup.", "We assume no trusted setup."),
                ("Latency falls by 12 percent.", "Latency falls by 42 percent."),
                ("For some inputs.", "For all inputs."),
                ("A exceeds B.", "B exceeds A."),
                (r"\newcommand{\model}{adaptive}", r"\newcommand{\model}{selective}"),
                ("Compare baseline A", "Compare baseline B"),
            ]:
                (root/"a.tex").write_text(old)
                (root/"b.tex").write_text(new)
                result = publication.manuscript_diff(root, "a.tex", "b.tex")
                self.assertFalse(result["carry_over_eligible"])
                self.assertTrue(result["review_reasons"])
            (root/"b.tex").write_text("Compare  baseline A")
            self.assertTrue(publication.manuscript_diff(root, "a.tex", "b.tex")["carry_over_eligible"])
            self.assertFalse(publication.manuscript_diff(root, "a.tex", "b.tex", evidence_changed=True)["carry_over_eligible"])

    def test_trace_both_directions(self):
        from crypto_checks.claim_trace import audit_claims
        tex = r"\section{Intro}\begin{theorem}\label{main}Text\end{theorem}"
        row = dict(node="C01@1", label="main", statement_id="s", type="theorem",
                   evidence=["L01@1"], locations=["Intro"], assumptions=["A"])
        state = dict(nodes={"C01@1":dict(deps=["L01@1"], crypto_contract=dict(assumptions=["A"])),
                            "L01@1":dict(deps=[])})
        def check(body, entry):
            return audit_claims(body, [entry], state, ["C01@1"])["ok"]
        self.assertTrue(check(tex, row))
        for bad in (dict(row, evidence=["L01@2"]), dict(row, assumptions=[]), dict(row, locations=["Conclusion"])):
            self.assertFalse(check(tex, bad))
        self.assertFalse(check(tex + r"\begin{lemma}Other\end{lemma}", row))
        state["nodes"]["L01@1"]["withdrawn"] = True
        self.assertFalse(check(tex, row))

    def test_core_source_workflow(self):
        import harness
        import json
        import library
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            harness.make(base, "demo")
            root = base / "demo"
            rows = json.loads((Path(__file__).parent / "fixtures/history/events.json").read_text(encoding="utf8"))
            for row in rows[:18]:
                for name in row["files"]:
                    (root / name).parent.mkdir(parents=True, exist_ok=True)
                    (root / name).write_text(name, encoding="utf8")
            rows[1]["action"]["access_level"] = "abstract_only"
            result = harness.execute(base, "demo", "apply", at=0,
                                     actions=[row["action"] for row in rows[:17]], with_plan=True)
            self.assertEqual(result["stage"], "source_review")
            lock = rows[17]["action"]
            with self.assertRaisesRegex(ValueError, "补读"):
                harness.execute(base, "demo", "apply", at=result["rev"], actions=[lock])
            pdf = base / "full.pdf"
            pdf.write_bytes(b"%PDF-1.4 fixture")
            state = harness.execute(base, "demo", "status")["state"]
            event, _ = library.attachment(root, state, "S01@1", pdf)
            result = harness.execute(base, "demo", "apply", at=result["rev"], actions=[event])
            (root/"reviews/read.md").write_text("independent report")
            review = dict(op="source_review", source="S01@2", previous="S01@1", locator="p. 4",
                          affected_claims=["C01@1"], impact="no_change",
                          report=dict(file="reviews/read.md", context="reader", independent=True))
            for bad in (dict(review, affected_claims=[]), dict(review, report=dict(review["report"], context="ad"))):
                with self.assertRaises(ValueError):
                    harness.execute(base, "demo", "apply", at=result["rev"], actions=[bad])
            result = harness.execute(base, "demo", "apply", at=result["rev"], actions=[review, lock])
            self.assertTrue(result["ok"])
            self.assertEqual(harness.execute(base, "demo", "verify")["reading_queue"], [])

    def test_source_gate(self):
        from engine.sources import blockers
        s = dict(nodes={"S01@1":dict(access_level="abstract_only", location="p1"),
                        "L01@1":dict(deps=["S01@1"]), "C01@1":dict(deps=["L01@1"])})
        self.assertTrue(blockers(s, ["C01@1"]))
        self.assertFalse(blockers(s, ["C02@1"]))
        s["nodes"]["S01@2"] = dict(previous="S01@1")
        for impact in ("covered", "uncertain", "partial_overlap", "requires_revision", "no_change"):
            s["source_reviews"] = {"S01@2":dict(impact=impact, affected_claims=["C01@1"])}
            self.assertEqual(bool(blockers(s, ["C01@1"])), impact != "no_change")
        s["nodes"]["S01@2"]["withdrawn"] = True
        self.assertTrue(blockers(s, ["C01@1"]))

class History(unittest.TestCase):
    def test_replay_and_upgrade(self):
        for version in (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, "mixed"):
            with self.subTest(version=version), tempfile.TemporaryDirectory() as tmp:
                self.replay(Path(tmp), version)

    def replay(self, base, version):
        import json
        import harness
        import storage
        from checks import FINAL, REFEREES

        harness.make(base, "legacy")
        root = base / "legacy"
        journal = storage.parse((root / storage.JOURNAL).read_text(encoding="utf8"))
        rows = json.loads((Path(__file__).parent / "fixtures/history/events.json").read_text(encoding="utf8"))
        def report(path):
            return dict(file=path, context=path, independent=True)

        experiment = dict(op="register", id="X01@1", deps=["S01@1"], author="test",
                          file="x.md", raw=["data.txt"], reproduction=report("repro.md"))
        rows.insert(7, dict(action=experiment, files=["x.md", "data.txt", "repro.md"]))
        for role in REFEREES[:3] if version == 1 else REFEREES:
            if version in (5, "mixed") and role == "correctness":
                continue
            path = f"reviews/v2/{role}.md"
            rows.append(dict(action=dict(op="review", id="M02@1", role=role, cleared=True,
                                         report=report(path)), files=[path]))
        finish = dict(op="finish", id="M02@1", checks=dict.fromkeys(FINAL, True), report=report("audit.md"))
        files = ["audit.md"]
        if version != 1:
            for field in ("summary", "disclosure", "policy_review", "responses"):
                finish[field] = field + ".md"
                files.append(finish[field])
            finish.update(assessment=dict(technical="t", novelty="n", experiments="e", formal="f", risks=[]),
                          packages=dict(anonymous={}, internal={}),
                          archive_check=dict(ok=True, sha256=dict(anonymous="a"*64, internal="b"*64)))
        rows.append(dict(action=finish, files=files))
        for rev, row in enumerate(rows, 1):
            v = min(5, 2 + (rev-1)//8) if version == "mixed" else version
            action, names = row["action"], row["files"]
            if v >= 6 and action["op"] == "preflight":
                action["diagnostics"] = {"claim_trace_version": 1}
                if v >= 8:
                    action["diagnostics"].update(template_audit=1, generated_files={})
            if v == 5 and action["op"] == "manuscript" and action["id"] == "M02@1":
                action["revision_diff"] = dict(previous_manuscript="M01@1", math_or_cite_changed=False,
                                               carry_over_eligible=["correctness"])
                original = next(r["action"]["report"] for r in rows if r["action"].get("role") == "correctness")
                action["carried_reviews"] = dict(correctness=dict(cleared=True, carried_from="M01@1", report=original))
            if action["op"] == "outline" and v < 5:
                action["analysis"] = "analysis.md"
                names.append("analysis.md")
            if action["op"] == "preflight" and v < 5:
                action.update(editor="editor", edits=action["source"]+".md")
                if v >= 3:
                    names.append(action["edits"])
            hashes = {}
            for name in names:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                if not path.exists():
                    content = {"pdf":"%PDF-1.4", "json":"[]"}.get(path.suffix[1:], name)
                    path.write_bytes(content.encode())
                hashes[name] = harness.evidence(root, name)
            if v >= 9 and action["op"] == "preflight":
                action["diagnostics"].update(pages=1, checked_pages=[1], visual_priority_pages=[1],
                                             visual_report=action["visual"]["file"], visual_pdf=action["pdf"],
                                             pdf_sha256=hashes[action["pdf"]])
            record = dict(rev=rev, time=journal["header"]["created"], action=action,
                          files=hashes, prev=journal["tip"])
            if v != 1:
                record["contract"] = v
            journal["events"].append(record)
            journal["tip"] = storage.checksum(record)
        storage.atomic(root / storage.JOURNAL, storage.encode(journal)+"\n")
        harness.execute(base, "legacy", "sync", at=len(rows))
        self.assertEqual(harness.execute(base, "legacy", "status")["state"]["phase"], "ready")
        harness.execute(base, "legacy", "apply", at=len(rows),
                        actions=[dict(op="withdraw", id="S01@1", reason="fixture")])
        saved, state, _ = storage.load(root)
        self.assertEqual(saved["events"][:-1], journal["events"])
        self.assertEqual(saved["events"][-1]["contract"], 11)
        for key in ("C01@1", "L01@1", "X01@1", "M02@1"):
            self.assertTrue(state["nodes"][key]["withdrawn"])
        self.assertEqual(state["subgoals"]["G01"]["status"], "open")
        self.assertTrue(harness.execute(base, "legacy", "verify")["ok"])
