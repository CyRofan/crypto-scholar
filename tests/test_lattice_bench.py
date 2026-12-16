"""Regression for the evaluation protocol and coverage evidence checks."""

import importlib.util
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "bench/lattice-v1"
sys.path.insert(0, str(ROOT / "tools"))
from checks import novelty, rank

spec = importlib.util.spec_from_file_location("benchscore", BENCH / "score.py")
benchscore = importlib.util.module_from_spec(spec)
spec.loader.exec_module(benchscore)


class LatticeBench(unittest.TestCase):
    def test_scoring_missing_unknown_and_duplicate(self):
        key = {"a": "D", "b": "I", "c": "N", "d": "G"}
        answer = {"id": "a", "label": "I", "refs": [], "reason": "代入", "limit": "假设"}
        result = benchscore.score(key, [answer, dict(answer, id="c", label="G")])
        self.assertEqual(result["covered"], 1)
        self.assertEqual(result["exact"], 0)
        self.assertEqual(result["unknown"], 2)
        self.assertEqual(result["false_cover"], 1)
        with self.assertRaises(ValueError):
            benchscore.score(key, [answer, answer])

    def test_protocol_results(self):
        for version, groups, count in [
            ("baseline", "AB", 12),
            ("baseline", "X", 4),
            ("after", "AB", 12),
            ("after", "X", 4),
            ("after", "H", 4),
        ]:
            data = benchscore.evaluate(BENCH / version, groups, True)
            self.assertEqual(data["n"], count)
            self.assertLessEqual(data["exact_with_evidence"], data["exact"])
            self.assertEqual(data["n"], data["positives"] + data["controls"])

    def test_wrong_clear_against_real_coverage_paths(self):
        # Use the frozen key to construct inconsistent declarations, not as a classifier.
        labels = benchscore.read(BENCH / "key.json") | benchscore.read(BENCH / "extension.json")
        seen = set()
        for group in "ABX":
            for row in benchscore.read(BENCH / "baseline" / f"{group}.json"):
                kind = {"D": "direct", "I": "specialization", "G": "transform"}.get(
                    labels[row["id"]]
                )
                if not kind:
                    continue
                seen.add(row["id"])
                path = {
                    "kind": kind,
                    "source": "S01@1",
                    "locator": row["refs"][0],
                    "mapping": row["reason"],
                    "result": "full",
                }
                with self.subTest(row=row["id"]):
                    data = {
                        "decision": "clear",
                        "claim": "C01@1",
                        "sources": ["S01@1"],
                        "file": "case.md",
                        "scope": row["limit"],
                        "paths": [path],
                        "layers": {
                            k: row["reason"]
                            for k in (
                                "direct",
                                "specialization",
                                "transform",
                                "composition",
                                "residual",
                            )
                        },
                    }
                    with self.assertRaises(ValueError):
                        novelty(data)
                    self.assertFalse(novelty(dict(data, decision="covered"))["eligible"])
        self.assertEqual(len(seen), 11)

    def test_published_examples(self):
        rows = [
            json.loads(line)
            for line in next((ROOT / "docs").glob("10-*.md")).read_text().splitlines()
            if line.startswith("{")
        ]
        self.assertFalse(rank(rows[0]["topics"], for_offer=True)[0]["excluded"])
        claim = next(row for row in rows if "novelty" in row)
        self.assertTrue(novelty(claim["novelty"])["eligible"])
