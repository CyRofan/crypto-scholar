import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import harness
from checks import advise_venue


class Publishing(unittest.TestCase):
    def test_ranking(self):
        data = dict(domain="implementation", theory="incremental", empirical="dp", pareto=0,
                    formal="none", claims=["C01@1"])
        result = advise_venue(data)
        self.assertIn("CHES/TCHES", result["excluded"])
        self.assertIn("CCS", result["excluded"])
        self.assertEqual(len(result["ranked"][result["primary"]]["parts"]), 7)
        self.assertEqual(len(set(result["roles"].values())), 3)
        self.assertEqual(advise_venue(dict(data, empirical="AVX2"))["primary"], "CHES/TCHES")
        self.assertFalse(advise_venue(dict(data, pages=999))["ok"])
        self.assertIn("ACNS", advise_venue(dict(data, policy_status={"ACNS":"blocked"}))["excluded"])
        self.assertEqual(advise_venue(dict(data, kind="journal"))["primary"], "IEEE TIFS")
        self.assertIn("PKC", advise_venue(dict(data, domain="public-key", template="llncs"))["candidates"])
        with self.assertRaises(ValueError):
            advise_venue(dict(data, weights={"ACNS":{"domain":100}}))

    def test_old_ranking_and_constraints(self):
        data = dict(domain="public-key", theory="incremental", empirical="math", pareto=0, formal="none")
        self.assertEqual(advise_venue(data, version=1)["primary"], "PKC")
        scores = advise_venue(dict(data, weights={"PKC":dict(domain=100, innovation=0, theory=0,
                              empirical=0, audience=0, length=0, policy=0)}))
        self.assertEqual(scores["ranked"]["PKC"]["score"], 100)
        self.assertIn("PKC", advise_venue(dict(data, pages=26))["excluded"])
        self.assertIn("PKC", advise_venue(dict(data, anonymous=False))["excluded"])

    def test_catalog_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            def cli(*args):
                with mock.patch.object(sys, "argv", ["harness", "--root", tmp, *args]):
                    return harness.main()
            names = cli("venue-list")["venues"]
            self.assertEqual(len(names), 17)
            profiles = {name: cli("venue-show", "--venue", name) for name in names}
            self.assertEqual(len({v["planning"]["slug"] for v in profiles.values()}), len(names))
            self.assertEqual(profiles["USENIX Security"]["policies"][0]["venue"], "USENIX Security")
            self.assertEqual(profiles["NDSS"]["planning"]["slug"], "ndss")
            result = cli("venue-show", "--venue", "PKC", "--edition", "2025")
            self.assertEqual(result["policies"][0]["page_limit"], 30)
            self.assertEqual(result["policies"][0]["status"], "historical")
            with self.assertRaises(ValueError):
                cli("venue-show", "--venue", "PKC", "--edition", "unknown")

    def test_template(self):
        from crypto_checks.venue_library import template_check
        venue = {"policy":{"class":"llncs", "kind":"target_draft", "identity":"PKC", "rules":{}}}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            def check(tex):
                return template_check(root, "main.tex", venue, tex)
            valid = r"\documentclass[runningheads]{llncs}\bibliographystyle{splncs04}"
            self.assertTrue(check(valid)["ok"])
            self.assertTrue(check(valid)["warnings"])
            self.assertTrue(check(valid+r"\includegraphics[width=\textwidth]{figure}")["ok"])
            for bad in [r"\usepackage{geometry}", r"\setlength{\textwidth}{19cm}",
                        r"\fontsize{8}{10}", r"\bibliographystyle{plain}"]:
                self.assertFalse(check(valid+bad)["ok"])
            self.assertFalse(check(r"\documentclass[9pt]{llncs}")["ok"])
            (root/"llncs.cls").write_text("changed")
            self.assertFalse(check(valid)["ok"])

    def test_numeric_macros_and_revisions(self):
        from crypto_checks.semantic_diff import classify
        macro = r"\newcommand{\ResultAChange}{12.00\%}"
        old = macro + r"\section{Introduction}We prove this."
        new = macro + r"\section{Introduction}Here, we prove this."
        self.assertEqual(classify(old, new, [])[0], "prose_only")
        self.assertEqual(classify(old, new.replace("12.00", "13.00"), [])[0], "structural_change")

    def test_usenix_template(self):
        from crypto_checks.venue_library import template_check
        venue = dict(policy={"identity":"USENIX Security", "kind":"target_draft", "class":"article", "rules":{}})
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = r"\documentclass[twocolumn,letterpaper,10pt]{article}\usepackage{usenix2019_v3}"
            self.assertTrue(template_check(root, "main.tex", venue, source)["ok"])
            for bad in (source.replace("10pt", "9pt"), source.replace("usenix2019_v3", "other")):
                self.assertFalse(template_check(root, "main.tex", venue, bad)["ok"])

    def test_rounding(self):
        from crypto_checks.table_generation import rounded, escape
        self.assertEqual(rounded("1.225", 2), "1.22")
        self.assertEqual(rounded("-0.004", 2), "0.00")
        self.assertEqual(rounded("1.235", 2), "1.24")
        self.assertEqual(escape("a_b%"), r"a\_b\%")

    def test_regeneration(self):
        from crypto_checks.table_generation import generate
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            config = dict(metric="duration", unit="ms", measurement="wall_clock", output="out")
            state = dict(nodes={"X01@1":dict(experiment=config)}, reruns={"X01@1":dict(ok=True)})
            row = dict(node="X01@1", source_field="new", baseline="base", label="tab:example", **config)
            (root/"claims.json").write_text(json.dumps([row]))
            (root/"out").write_text("fixture")
            result = dict(aggregates=dict(base="0", new="1"), baseline="base")
            with mock.patch("crypto_checks.table_generation.audit_experiment", return_value=result):
                generated = generate(root, state, "claims.json", write=True)
                self.assertEqual(generated["records"][0]["values"]["Change"], "N/A")
                self.assertFalse(generate(root, state, "claims.json", checked=[])["ok"])
                macros = (root/"results-macros.tex").read_text()
                with self.assertRaisesRegex(ValueError, "覆盖"):
                    generate(root, state, "claims.json", text=macros+r"\renewcommand{\ResultAValue}{100}")
                path = root/"results-macros.tex"
                path.write_text("tampered")
                self.assertFalse(generate(root, state, "claims.json", write=True)["ok"])
                self.assertEqual(path.read_text(), "tampered")
