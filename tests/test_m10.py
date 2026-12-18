import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import harness
import publication
from diagnostic_cache import DiagnosticCache
import test_workflow_and_harness as fixtures


class Caching(unittest.TestCase):
    def test_namespace_and_corruption(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            fn = mock.Mock(return_value={"valid":True})
            for role, value in (("audit", 1), ("audit", 1), ("audit", 2), ("check", 1)):
                cache = DiagnosticCache(root, role)
                cache.get("scan", value, fn)
            self.assertEqual(fn.call_count, 3)
            for path in cache.folder.glob("*.json"):
                path.write_text("broken")
            self.assertEqual(cache.get("scan", 1, fn), {"valid":True})
            self.assertEqual(fn.call_count, 4)
            DiagnosticCache(root, "check", enabled=False).get("scan", 1, fn)
            self.assertEqual(fn.call_count, 5)

    def test_cache_cannot_authorize(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            fixtures._write_pdf(root, "main.pdf")
            fixtures._write(root, "main.log", "Output written on main.pdf")
            fixtures._write(root, "claims.json", '[{"node":"C01@1","label":"x"}]')
            tex = r"\documentclass{article}\begin{document}\section{Introduction}\label{x}Text.\end{document}"
            fixtures._write(root, "main.tex", tex)
            state = dict(venue=dict(policy={"class":"article","pages":10,"anonymous":False,"sections":[]}),
                         nodes={"C01@1":{"file":"claim"}}, writing=dict(claims=["C01@1"]))
            item = dict(source="main.tex", pdf="main.pdf", log="main.log", mapping="claims.json", visual_limit=6)
            def preview():
                return publication.preflight(root, state, item, cache=DiagnosticCache(root, "preview"))
            with mock.patch.object(publication.subprocess, "run", side_effect=fixtures._fake_pdfinfo_run), \
                 mock.patch.object(publication.shutil, "which", return_value=sys.executable):
                self.assertTrue(preview()["ok"])
                self.assertGreaterEqual(preview()["cache"]["hits"], 4)
                fixtures._write(root, "main.tex", tex.replace("Text", "HTTP 403"))
                self.assertFalse(preview()["ok"])
                with mock.patch.object(DiagnosticCache, "get", side_effect=AssertionError):
                    self.assertFalse(publication.preflight(root, state, item)["ok"])

class Expansion(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root, self.plan = fixtures.TestWorkflowAndHarness()._bootstrap_research(self.base)
        self.request = dict(role="summarizer", route="A")
        self.packet = harness.pack(self.base, "demo", **self.request)
        self.key = self.packet["suggested_task_id"]
        self.path = "sources/s1.md"
        self.rev = self.plan["rev"]

    def apply(self, *actions):
        result = harness.execute(self.base, "demo", "apply", at=self.rev, actions=list(actions))
        self.rev = result["rev"]
        return result

    def task(self, status, **opts):
        return dict(op="task", task_id=self.key, input_digest=self.packet["input_digest"], status=status, **opts)

    def expand(self, path, reason="verify premise", task=None):
        with mock.patch.object(sys, "argv", ["harness", "--root", str(self.base), "pack-expand", "demo",
                              "--task", task or self.key, "--input", path, "--reason", reason]):
            result = harness.main()
        self.rev = result["rev"]
        return result

    def test_expansion(self):
        self.assertIn(self.path, self.packet["available_on_request"])
        self.assertNotIn(self.path, self.packet["inputs"])
        self.apply(self.task("planned", request=self.request, attempt=1, context="summary-check"))
        with self.assertRaises(ValueError):
            self.expand(self.path)
        self.apply(self.task("dispatched"), self.task("running"))
        for path in ("STATE.md", "../secret", "novelty/t1.md", "topics/t1.md", ".harness.json"):
            with self.assertRaises(ValueError):
                self.expand(path)
        with self.assertRaises(ValueError):
            self.expand(self.path, "")
        result = self.expand(self.path)
        self.assertEqual(result["content"], (self.root/self.path).read_bytes().decode())
        self.assertEqual(result["sha256"], harness.digest(self.root/self.path))
        with self.assertRaises(ValueError):
            self.expand(self.path)
        report = "reviews/task.md"
        fixtures._write(self.root, report, "summary")
        receipt = dict(context="summary-check", verdict="ok", limitations=[], proposed_events=[],
                       evidence_files=[report], input_tokens=77, output_tokens=12)
        self.apply(self.task("returned", receipt=receipt), self.task("validated"))
        self.apply(self.task("committed"))
        with self.assertRaises(ValueError):
            self.expand(self.path)
        state = harness.execute(self.base, "demo", "status")["state"]
        row = state["tasks"][self.key]["expansions"][0]
        self.assertEqual(row["reason"], "verify premise")
        usage = harness.task_usage(state)["unclassified"]
        self.assertEqual(usage["expanded_input_bytes"], result["size"])
        self.assertEqual(usage["input_tokens"], 77)
        self.assertEqual(usage["output_tokens"], 12)
        with mock.patch.object(sys, "argv", ["harness","--root",str(self.base),"metrics","demo"]):
            metrics = harness.main()
        self.assertEqual(metrics["reported_input_tokens"], 77)
        self.assertEqual(metrics["reported_output_tokens"], 12)
        self.assertEqual(usage["unique_input_bytes"] + usage["repeated_input_bytes"], usage["total_input_bytes"])
        self.assertTrue(harness.execute(self.base, "demo", "verify")["ok"])

    def test_stale(self):
        self.apply(self.task("planned", request=self.request, attempt=1, context="summary-check"),
                   self.task("dispatched"))
        self.apply(dict(op="begin", routes={"A":"C01@1"}))
        with self.assertRaises(ValueError):
            self.expand(self.path)


    def test_external_copy(self):
        folder = self.base/"participant"
        harness.pack(self.base,"demo", output=folder, **self.request)
        self.assertFalse((folder/self.path).exists())
        self.apply(self.task("planned", request=self.request, attempt=1, context="copy"),
                   self.task("dispatched"))
        argv = ["harness","--root",str(self.base),"pack-expand","demo","--task",self.key,
                "--input",self.path,"--reason","check source","--output",str(folder)]
        with mock.patch.object(sys,"argv",argv):
            response = harness.main()
            self.assertNotIn("content",response)
            self.assertEqual((folder/self.path).read_bytes(),(self.root/self.path).read_bytes())
            with self.assertRaises(ValueError):
                harness.main()

    def test_modified_expansion_rejected(self):
        self.apply(self.task("planned", request=self.request, attempt=1, context="summary-check"),
                   self.task("dispatched"))
        fixtures._write(self.root, self.path, "changed after dispatch")
        with self.assertRaises(ValueError):
            self.expand(self.path)

    def test_duplicate_input_accounting(self):
        state = dict(tasks={"first":dict(attempt=1, status="planned", resources={"x":9},
                                        resource_hashes=["x","x"])})
        usage = harness.task_usage(state)["unclassified"]
        self.assertEqual(usage["planned_input_bytes"],18)
        self.assertEqual(usage["repeated_input_bytes"],9)
        self.assertIsNone(usage["input_tokens"])


class Benchmark(unittest.TestCase):
    def test_benchmark(self):
        from benchmarks.run import run
        report = run(1)
        self.assertLess(report["pack"]["layered"]["initial_bytes"], report["pack"]["full"]["initial_bytes"])
        self.assertEqual(report["archive"]["rerun_count"], 2)
        self.assertEqual(report["archive"]["bundle_reruns"], 4)
        self.assertIsNone(report["scheduler"]["reported_input_tokens"])
        if "skipped" not in report["preflight"]:
            self.assertEqual(report["preflight"]["false_clearance"], 0)
            self.assertEqual(report["preflight"]["cache_hit_rate"], 1)
