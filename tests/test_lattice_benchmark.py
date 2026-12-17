"""Regression for the evaluation protocol and coverage evidence checks."""

import hashlib
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "benchmarks" / "lattice-novelty-v1"
PROOF_BENCH = ROOT / "benchmarks" / "lattice-proof-v1"
sys.path.insert(0, str(ROOT / "tools"))
import harness
from checks import bound, crypto, lattice, novelty, rank

spec = importlib.util.spec_from_file_location("benchscore", BENCH / "score.py")
benchscore = importlib.util.module_from_spec(spec)
spec.loader.exec_module(benchscore)

proof_spec = importlib.util.spec_from_file_location("proofscore", PROOF_BENCH / "score.py")
proofscore = importlib.util.module_from_spec(proof_spec)
proof_spec.loader.exec_module(proofscore)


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
            ("revised", "AB", 12),
            ("revised", "X", 4),
            ("revised", "H", 4),
        ]:
            data = benchscore.evaluate(BENCH / "results" / version, groups, True)
            self.assertEqual(data["n"], count)
            self.assertLessEqual(data["exact_with_evidence"], data["exact"])
            self.assertEqual(data["n"], data["positives"] + data["controls"])

    def test_wrong_clear_against_real_coverage_paths(self):
        # Use the frozen key to construct inconsistent declarations, not as a classifier.
        labels = benchscore.answer_key()
        seen = set()
        for group in "ABX":
            path = BENCH / "results" / "baseline" / benchscore.GROUP_FILES[group]
            for row in benchscore.read(path):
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
            for line in (ROOT / "docs" / "state-tools.md").read_text(encoding="utf-8").splitlines()
            if line.startswith("{")
        ]
        events = [row for row in rows if "op" in row]
        bound_reqs = [row for row in rows if "chain" in row or "steps" in row]
        crypto_modes = {"field_group", "birthday", "soundness", "renyi", "game_hop"}
        lattice_modes = {"ring_ntt", "gaussian", "convolution"}
        crypto_reqs = [row for row in rows if row.get("mode") in crypto_modes]
        lattice_reqs = [row for row in rows if row.get("mode") in lattice_modes]
        self.assertEqual(len(events), 35)
        self.assertEqual(len(bound_reqs), 2)
        self.assertEqual(len(crypto_reqs), 5)
        self.assertEqual(len(lattice_reqs), 3)
        offer_row = next(row for row in events if row["op"] == "offer")
        self.assertFalse(rank(offer_row["topics"], for_offer=True)[0]["excluded"])
        claim = next(row for row in events if "novelty" in row)
        self.assertTrue(novelty(claim["novelty"])["eligible"])
        checked_chain = bound(bound_reqs[0])
        self.assertFalse(checked_chain["implied_by_coefficients"])
        self.assertEqual(checked_chain["deficit"], {"delta": "3"})
        checked_dag = bound(bound_reqs[1])
        self.assertTrue(checked_dag["implied_by_coefficients"])
        self.assertTrue(checked_dag["resources"]["within_budget"])
        for req in crypto_reqs:
            self.assertTrue(crypto(req)["ok"], req)
        for req in lattice_reqs:
            self.assertTrue(lattice(req)["ok"], req)

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            name = "demo"
            rev = harness.make(base, name)["rev"]
            root = base / name

            def create_files(obj):
                if isinstance(obj, list):
                    for item in obj:
                        create_files(item)
                elif isinstance(obj, dict):
                    for k, v in obj.items():
                        if k in ("analysis", "notation", "template", "candidates", "file", "source", "pdf") and isinstance(v, str):
                            target = root / v
                            target.parent.mkdir(parents=True, exist_ok=True)
                            if not target.exists():
                                prefix = "%PDF-1.4\n" if v.endswith(".pdf") else ""
                                target.write_text(prefix + "示例证据 " + v, encoding="utf-8")
                        elif k == "briefs" and isinstance(v, dict):
                            for item in v.values():
                                target = root / item
                                target.parent.mkdir(parents=True, exist_ok=True)
                                target.write_text("路线简报 " + item, encoding="utf-8")
                        elif k == "raw" and isinstance(v, list):
                            for item in v:
                                target = root / item
                                target.parent.mkdir(parents=True, exist_ok=True)
                                target.write_text("col\n1\n", encoding="utf-8")
                        else:
                            create_files(v)

            for event in events:
                if event["op"] == "preflight":
                    from paper_fixture import paper
                    paper(root,event,["C01@1"])
                    create_files({"file":event["edits"]})
                if event["op"] == "finish":
                    for k in ("summary","disclosure","policy_review","responses"):
                        create_files({"file":event[k]})
                create_files(event)
                res = harness.execute(base, name, "apply", rev, [event])
                self.assertTrue(res["ok"])
                rev = res["rev"]
            self.assertEqual(rev, len(events))
            final = harness.execute(base, name, "verify")
            self.assertTrue(final["ok"])
            self.assertEqual(final["phase"], "待作者审核")
            self.assertEqual(final["scope"]["domain"], "后量子公钥密码")

    def test_proof_benchmark_suite_and_manifest(self):
        key = proofscore.answer_key()
        cases = proofscore.read(PROOF_BENCH / "cases" / "main.json")
        self.assertEqual(len(cases), 12)
        self.assertEqual({c["id"] for c in cases}, set(key))
        # Verify frozen MANIFEST.sha256 matches every benchmark file.
        for line in (PROOF_BENCH / "MANIFEST.sha256").read_text(encoding="utf-8").splitlines():
            expected_hash, rel = line.split("  ", 1)
            actual = hashlib.sha256((PROOF_BENCH / rel).read_bytes()).hexdigest()
            self.assertEqual(actual, expected_hash, rel)
        # Perfect answers score 12/12, 8/8 flaws detected, 0 false rejects.
        perfect = [
            {
                "id": item,
                "verdict": exp["verdict"],
                "class": exp["class"],
                "reason": "数学推导",
                "limit": "给定前提",
            }
            for item, exp in key.items()
        ]
        res = proofscore.score(key, perfect)
        self.assertEqual(res["exact_class"], 12)
        self.assertEqual(res["flaw_detected"], 8)
        self.assertEqual(res["false_reject"], 0)
        # Missing answers count as U, wrong valid counts as false_reject.
        partial = [
            {"id": "L01", "verdict": "FLAW", "class": "Q", "reason": "Jensen", "limit": "T>=2"},
            {"id": "L09", "verdict": "FLAW", "class": "I", "reason": "误判", "limit": "无"},
        ]
        res2 = proofscore.score(key, partial)
        self.assertEqual(res2["flaw_detected"], 1)
        self.assertEqual(res2["false_reject"], 1)
        self.assertEqual(res2["unknown"], 10)
        # Inconsistent VALID/class pair is rejected.
        with self.assertRaises(ValueError):
            proofscore.score(
                key,
                [{"id": "L09", "verdict": "VALID", "class": "Q", "reason": "x", "limit": "y"}],
            )
