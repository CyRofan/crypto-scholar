import os
from pathlib import Path
import tempfile
import unittest
import test_harness as fixtures
import publication


class Operations(unittest.TestCase):
    def test_doctor_missing_inputs(self):
        with tempfile.TemporaryDirectory() as folder:
            old = Path.cwd()
            try:
                os.chdir(folder)
                root = Path(folder)
                result = publication.doctor(cache=root / "absent", require_references=True)
                self.assertFalse(result["ok"])
                self.assertFalse(result["cache_writable"])
                (root / "references").mkdir()
                (root / "references" / "test.pdf").write_text("not PDF")
                self.assertFalse(publication.doctor(cache=root, require_references=True)["ok"])
                self.assertTrue((fixtures.ROOT / "tools" / "harness.py").exists())
            finally:
                os.chdir(old)

    def test_observations(self):
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "observations", fixtures.ROOT / "benchmarks/release-v1/observations.py"
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        row = dict(
            policy="A",
            case="a",
            attempt=1,
            reviewers=["r"],
            author="a",
            blind=True,
            qualified=False,
            tokens=100,
        )
        summary = module.summarize([row, dict(row, attempt=2, qualified=True, tokens=200)])
        self.assertEqual(summary["A"]["usage"]["tokens"]["per_qualified"], 300)
        self.assertIsNone(summary["A"]["usage"]["seconds"]["total"])
        self.assertIsNone(module.summarize([row])["A"]["usage"]["tokens"]["per_qualified"])
        for bad in [dict(row, reviewers=["a"]), dict(row, blind=False), dict(row, writing=1.1)]:
            with self.assertRaises(ValueError):
                module.summarize([bad])
