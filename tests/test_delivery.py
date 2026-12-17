import unittest
import zipfile
import test_harness as f
import harness
from profile_fixture import profile
from paper_fixture import paper


class Delivery(unittest.TestCase):
    def setUp(self):
        self.p = p = f.Project()
        p.setUp()
        self.addCleanup(p.doCleanups)
        p.select()
        p.one_round()
        p.sources()
        p.commit(p.claim())
        self.write = dict(op="write", claims=["C01@1"], target="A", file="venue.md")

    def test_legacy_three(self):
        p = self.p
        journal, state, _ = harness.load(p.root)
        events = [self.write, dict(op="manuscript", id="M01@1", author="w", source="a.tex", pdf="a.pdf")]
        events += [
            dict(op="review", role=k, id="M01@1", cleared=True, report=f.report(k))
            for k in ("correctness", "novelty", "fit")
        ]
        events.append(
            dict(op="finish", id="M01@1", checks=dict.fromkeys(f.FINAL, True), report=f.report("final"))
        )
        for action in events:
            names = set()
            harness.apply(state, action, names.add, replay=True)
            for path in names:
                p.put(path)
            record = dict(
                action=action,
                rev=len(journal["events"]) + 1,
                time=harness.stamp(),
                prev=journal["tip"],
                files={n: harness.evidence(p.root, n) for n in sorted(names)},
            )
            journal["events"].append(record)
            journal["tip"] = harness.checksum(record)
        (p.root / harness.JOURNAL).write_text(harness.encode(journal))
        (p.root / harness.VIEW).write_text(harness.render(journal, state))
        old = p.read()
        self.assertTrue(old["ok"], old["issues"])
        self.assertEqual(len(old["state"]["nodes"]["M01@1"]["reviews"]), 3)
        p.rev = old["rev"]
        p.commit(dict(op="reopen", reason="update"))
        p.reject(dict(self.write, venue="old"))

    def test_retarget(self):
        p = self.p
        p.commit(self.write)
        state = p.read()["state"]
        p.put("diff.md")
        p.commit(dict(op="retarget", diff="diff.md", reason="policy"))
        rule = dict(
            url="https://example.org",
            locator="p1",
            value="ok",
            checked="2020-01-01",
            confirmed=True,
            compatible=True,
        )
        rules = dict.fromkeys(
            "scope registration format length content anonymity ai dual fees".split(), rule
        )
        for kind in ("conference", "journal"):
            policy = dict(
                state["venue"]["policy"],
                kind=kind,
                rules=rules,
                deadline="2099-01-01T00:00:00+00:00" if kind == "conference" else "rolling",
            )
            candidate = dict(policy=policy, scores=[5, 4, 3, 2, 0], reasons=["test"] * 5)
            p.reject(dict(state["venue"], version=kind, policy=policy))
            p.commit(
                dict(
                    state["venue"],
                    version=kind,
                    policy=policy,
                    profile=profile(),
                    comparison=dict(candidates=[candidate]),
                )
            )
            self.assertIn("kind", p.read()["state"]["policy_changes"][kind]["changes"])
            write = dict(self.write, venue=kind, outline=kind)
            p.reject(write)
            section = dict(
                state["outline"]["sections"][0],
                rules=["length"],
                question="gap",
                definitions="model",
                conclusion="result",
                references=["S01@1"],
                evidence=["C01@1"],
            )
            p.reject(
                dict(state["outline"], version=kind, venue=kind, sections=[dict(section, evidence=[])])
            )
            p.commit(dict(state["outline"], version=kind, venue=kind, sections=[section]))
            p.reject(dict(state["approval"], version=kind, report=f.report("designer")))
            p.commit(dict(state["approval"], version=kind, report=f.report("review-" + kind)), write)
            if kind == "conference":
                p.put("extension.md")
                event = dict(
                    op="deadline_update",
                    venue=kind,
                    date=harness.stamp()[:10],
                    source="extension.md",
                    report=f.report("extension-review"),
                    deadline="2100-01-01T00:00:00+00:00",
                )
                p.reject(dict(event, deadline=policy["deadline"]))
                p.commit(event)
                state2 = p.read()["state"]
                self.assertEqual(state2["approval"]["version"], kind)
                self.assertEqual(state2["venues"][kind]["policy"]["deadline"], policy["deadline"])
            p.commit(dict(op="retarget", diff="diff.md", reason="new"))

    def test_archive(self):
        p = self.p
        (p.root / "run.py").write_text("print(input())")
        for path in ("in", "out"):
            (p.root / path).write_text("42\n")
        exp = dict(
            script="run.py", input="in", output="out", environment="python", seed="1", tolerance=0
        )
        p.commit(
            dict(
                op="register",
                id="X04@1",
                deps=[],
                file="x.md",
                raw=["out"],
                author="x",
                reproduction=f.report("rerun"),
                experiment=exp,
            ),
            self.write,
        )
        mid = "M01@1"
        ms = dict(
            op="manuscript",
            id=mid,
            source="a.tex",
            pdf="a.pdf",
            author="writer",
            supplementary_evidence=["X04@1"],
        )
        pre = dict(
            ms,
            op="preflight",
            log="a.log",
            mapping="map.json",
            visual=f.report("visual"),
            editor="editor",
        )
        paper(p.root, pre, ["C01@1"])
        p.put("edits.md")
        pre["edits"] = "edits.md"
        pre["title_page"] = "optional-title.md"
        p.put(pre["title_page"])
        p.reject(pre)
        p.reject(dict(op="rerun", id="X04@1"))
        p.rev = harness.execute(
            p.base,
            p.name,
            "apply",
            p.rev,
            [dict(op="rerun", id="X04@1")],
            approved=[harness.digest(p.root / "run.py")],
        )["rev"]
        p.commit(pre)
        original = (p.root / "a.tex").read_bytes()
        (p.root / "a.tex").write_bytes(original + b"%changed")
        with self.assertRaises(ValueError):
            harness.execute(p.base, p.name, "apply", p.rev, [ms])
        (p.root / "a.tex").write_bytes(original)
        p.rev = harness.execute(p.base, p.name, "apply", p.rev, [ms])["rev"]
        packet = harness.pack(p.base, p.name, "referee", referee_role="correctness")
        self.assertIn("run.py", packet["allowed_files"])
        finish = dict(op="finish", id=mid, checks=dict.fromkeys(f.FINAL, True), report=f.report("final"))
        for role in f.REFEREES:
            review = dict(op="review", role=role, id=mid, cleared=True, report=f.report(role))
            if role == "writing":
                p.reject(finish)
                p.reject(dict(review, report=f.report("editor")))
            p.commit(review)
        p.reject(finish)
        from unittest.mock import patch

        authorized = [harness.digest(p.root / "run.py")]
        before = (p.root / harness.JOURNAL).read_bytes()
        with patch("harness.run_experiment", return_value=dict(ok=False)):
            with self.assertRaisesRegex(ValueError, "解压复跑失败"):
                p.commit(finish, approved=authorized)
        self.assertEqual(before, (p.root / harness.JOURNAL).read_bytes())
        p.commit(finish, approved=authorized)
        folder = p.base / "export"
        with self.assertRaises(ValueError):
            harness.package(p.base, p.name, folder)
        from unittest.mock import patch

        with patch("harness.run_experiment", return_value=dict(ok=False)):
            failed = harness.package(p.base, p.name, folder, [harness.digest(p.root / "run.py")])
            self.assertFalse(failed["ok"])
            self.assertFalse(folder.exists())
        with patch.object(harness.sys, "version", "3.99.0 synthetic"):
            result = harness.package(p.base, p.name, folder, authorized)
        self.assertTrue(result["reruns"][0]["ok"])
        with zipfile.ZipFile(folder / "internal.zip") as z:
            self.assertIn("optional-title.md", z.namelist())
        self.assertEqual(result["sha256"], p.read()["state"]["final"]["archive_check"]["sha256"])
        p.root.rename(p.base / "offline")
        try:
            with self.assertRaises(ValueError):
                harness.verify_bundle(folder, result["sha256"])
            independent = harness.verify_bundle(folder, result["sha256"], authorized)
            self.assertTrue(independent["reruns"][0]["ok"])
            with self.assertRaisesRegex(ValueError, "摘要"):
                harness.verify_bundle(folder, dict(result["sha256"], internal="0" * 64), authorized)
        finally:
            (p.base / "offline").rename(p.root)
        with zipfile.ZipFile(folder / "anonymous.zip") as z:
            self.assertEqual(z.namelist(), ["paper.pdf"])
        p.commit(dict(op="withdraw", id="X04@1", reason="input"))
        state = p.read()["state"]
        self.assertIsNone(state["final"])
        self.assertNotIn("withdrawn", state["nodes"]["C01@1"])

    def test_failed_rerun(self):
        p = self.p
        (p.root / "entry.py").write_text("print(0)")
        (p.root / "values").write_text("1\n")
        (p.root / "expected").write_text("2\n")
        exp = dict(
            script="entry.py",
            input="values",
            output="expected",
            environment="python",
            seed="0",
            tolerance=0,
        )
        p.commit(
            dict(
                op="register",
                id="X01@1",
                file="x.md",
                deps=[],
                raw=["expected"],
                experiment=exp,
                author="x",
                reproduction=f.report("r"),
            )
        )
        outcome = harness.execute(
            p.base,
            p.name,
            "apply",
            p.rev,
            [dict(op="rerun", id="X01@1")],
            approved=[harness.digest(p.root / "entry.py")],
        )
        self.assertFalse(outcome["rerun"]["ok"])
        state = p.read()["state"]
        self.assertIn("withdrawn", state["nodes"]["X01@1"])
        self.assertNotIn("withdrawn", state["nodes"]["C01@1"])

    def test_graphics_frozen(self):
        p = self.p
        p.commit(self.write)
        pre = dict(
            op="preflight",
            id="M01@1",
            source="a.tex",
            author="writer",
            pdf="a.pdf",
            log="a.log",
            mapping="map.json",
            visual=f.report("visual"),
            editor="editor",
            edits="edits.md",
        )
        paper(p.root, pre, ["C01@1"])
        p.put("edits.md")
        tex = p.root / "a.tex"
        tex.write_text(tex.read_text().replace("Result.", r"\includegraphics{fig}"))
        p.reject(pre)
        p.put("fig.png")
        p.commit(pre)
        self.assertIn("fig.png", p.read()["state"]["preflight"]["checked"])
        (p.root / "fig.png").write_bytes(b"modified")
        self.assertFalse(p.read("verify")["ok"])
