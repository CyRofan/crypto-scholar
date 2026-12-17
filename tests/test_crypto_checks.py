"""Unit tests for modular deterministic cryptography checks and contract validators."""

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import checks  # noqa: E402
import publication  # noqa: E402


class TestCryptoChecks(unittest.TestCase):
    def test_game_hop_forking_multi_instance_and_bottleneck(self):
        req = {
            "mode": "game_hop",
            "games": [
                {"from": "G0", "to": "G1", "kind": "multi_instance", "instances": "N_u", "tight": False},
                {"from": "G1", "to": "G2", "kind": "identical_until_bad", "bad_event": "coll", "delta": "q^2 / 2^256"},
                {"from": "G2", "to": "G3", "kind": "forking", "queries": "q", "challenge_space": "2^256"},
                {"from": "G3", "to": "G4", "kind": "computational", "assumption": "DL", "delta": "eps_dl"},
            ],
            "final_advantage": 0,
            "substitutions": {"N_u": "2^20", "q": "2^30", "eps_dl": "2^-240"},
            "target_bits": 80,
        }
        res = checks.crypto(req)
        self.assertTrue(res["ok"])
        self.assertFalse(res["vacuous"])
        self.assertEqual(res["assumptions"], ["DL"])
        self.assertIn("bottleneck_hop", res)
        self.assertEqual(len(res["bit_loss_breakdown"]), 4)

    def test_game_hop_vacuous_detected(self):
        req = {
            "mode": "game_hop",
            "games": [
                {"from": "G0", "to": "G1", "kind": "qrom_o2h", "queries": "q", "extract_bound": "eps"},
            ],
            "substitutions": {"q": "2^40", "eps": "2^-60"},
            "target_bits": 80,
        }
        res = checks.crypto(req)
        self.assertFalse(res["ok"])
        self.assertTrue(res["vacuous"])

    def test_folding_pass_and_norm_explosion_fail(self):
        ok_res = checks.crypto(
            {
                "mode": "folding",
                "steps": 16,
                "field_size": "2^128",
                "degree": 3,
                "fiat_shamir_queries": "2^32",
                "target_bits": 80,
            }
        )
        self.assertTrue(ok_res["ok"])

        bad_norm = checks.crypto(
            {
                "mode": "folding",
                "steps": 40,
                "field_size": "2^128",
                "degree": 2,
                "initial_norm": 16,
                "challenge_norm_bound": 4,
                "max_norm": "2^60",
            }
        )
        self.assertFalse(bad_norm["ok"])
        self.assertTrue(any("范数增长" in m for m in bad_norm["issues"]))

    def test_symmetric_attack_nontriviality(self):
        valid = checks.crypto(
            {
                "mode": "symmetric_attack",
                "key_bits": 128,
                "block_bits": 128,
                "time_log2": 110,
                "data_log2": 64,
                "memory_log2": 60,
                "attack_kind": "key_recovery",
            }
        )
        self.assertTrue(valid["ok"])
        self.assertEqual(valid["gain_bits"], 18.0)

        trivial = checks.crypto(
            {
                "mode": "symmetric_attack",
                "key_bits": 128,
                "block_bits": 128,
                "time_log2": 129,
                "data_log2": 130,
                "attack_kind": "key_recovery",
            }
        )
        self.assertFalse(trivial["ok"])
        self.assertGreaterEqual(len(trivial["issues"]), 2)

    def test_threshold_mpc_bounds(self):
        good = checks.crypto(
            {
                "mode": "threshold",
                "parties": 7,
                "corruption": 2,
                "threshold": 4,
                "network": "sync",
                "adversary": "active",
                "setting": "information_theoretic",
            }
        )
        self.assertTrue(good["ok"])

        bad_liveness = checks.crypto(
            {
                "mode": "threshold",
                "parties": 5,
                "corruption": 2,
                "threshold": 4,
                "network": "async",
                "adversary": "active",
                "setting": "computational",
            }
        )
        self.assertFalse(bad_liveness["ok"])
        self.assertGreaterEqual(len(bad_liveness["issues"]), 2)

    def test_lattice_smoothing_rejection_and_core_svp(self):
        sm_ok = checks.lattice(
            {"mode": "smoothing", "dimension": 512, "epsilon": "2^-64", "convention": "sigma", "value": 4.5}
        )
        self.assertTrue(sm_ok["ok"])
        sm_fail = checks.lattice(
            {"mode": "smoothing", "dimension": 512, "epsilon": "2^-64", "convention": "sigma", "value": 0.5}
        )
        self.assertFalse(sm_fail["ok"])

        rej_ok = checks.lattice(
            {"mode": "rejection_sampling", "shift_norm": 100, "sigma": 1200, "max_repetitions": 4.0, "renyi_order": 32}
        )
        self.assertTrue(rej_ok["ok"])
        rej_bad = checks.lattice(
            {"mode": "rejection_sampling", "shift_norm": 100, "sigma": 50, "max_repetitions": 10.0}
        )
        self.assertFalse(rej_bad["ok"])

        svp_kyber = checks.lattice({"mode": "core_svp", "n": 768, "q": 3329, "sigma": 1.0, "target_bits": 120})
        self.assertTrue(svp_kyber["ok"])
        self.assertGreater(svp_kyber["classical_core_svp_bits"], 120)

        svp_weak = checks.lattice({"mode": "core_svp", "n": 128, "q": 3329, "sigma": 1.0, "target_bits": 128})
        self.assertFalse(svp_weak["ok"])

    def test_crypto_contract_compatibility_checks(self):
        c_std = checks.validate_crypto_contract(
            {
                "model": "standard",
                "assumptions": ["MLWE"],
                "security_notion": "IND-CCA2",
                "bound_type": "concrete",
                "target_bits": 128,
                "vacuous_checked": True,
            }
        )
        l_rom = checks.validate_crypto_contract(
            {
                "model": "rom",
                "assumptions": ["MLWE", "MSIS"],
                "security_notion": "OW-CPA",
                "bound_type": "asymptotic",
            }
        )
        issues = checks.check_contract_compatibility(c_std, [("L01@1", l_rom)])
        self.assertEqual(len(issues), 2)  # model downgrade + missing MSIS assumption

        c_qrom = checks.validate_crypto_contract(
            {"model": "qrom", "assumptions": ["MLWE", "MSIS"], "security_notion": "IND-CCA2", "bound_type": "asymptotic"}
        )
        qrom_issues = checks.check_contract_compatibility(c_qrom, [("L01@1", l_rom)])
        self.assertEqual(len(qrom_issues), 1)  # QROM cannot blindly reuse classical ROM lemma

        with self.assertRaises(ValueError):
            checks.validate_crypto_contract(
                {"model": "standard", "assumptions": ["LWE"], "security_notion": "CPA", "bound_type": "concrete"}
            )

    def test_manuscript_diff_prose_vs_math(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            v1 = root / "v1.tex"
            v2_prose = root / "v2_prose.tex"
            v2_math = root / "v2_math.tex"
            base = (
                r"\documentclass{article}\begin{document}"
                r"\section{Introduction}We prove bound $2^{-128}$~\cite{ref1}."
                r"\begin{theorem}\label{thm:main}Advantage $\le 2^{-128}$.\end{theorem}"
                r"\end{document}"
            )
            prose = (
                r"\documentclass{article}\begin{document}"
                r"\section{Introduction}In this paper, we establish bound $2^{-128}$~\cite{ref1}."
                r"\begin{theorem}\label{thm:main}Advantage $\le 2^{-128}$.\end{theorem}"
                r"\end{document}"
            )
            math_changed = (
                r"\documentclass{article}\begin{document}"
                r"\section{Introduction}We prove bound $2^{-80}$~\cite{ref1}."
                r"\begin{theorem}\label{thm:main}Advantage $\le 2^{-128}$.\end{theorem}"
                r"\end{document}"
            )
            v1.write_text(base, encoding="utf-8")
            v2_prose.write_text(prose, encoding="utf-8")
            v2_math.write_text(math_changed, encoding="utf-8")

            d_prose = publication.manuscript_diff(root, "v1.tex", "v2_prose.tex")
            self.assertFalse(d_prose["math_or_cite_changed"])
            self.assertEqual(d_prose["carry_over_eligible"], ["correctness", "novelty"])
            self.assertEqual(d_prose["changed_sections"], ["Introduction"])

            d_math = publication.manuscript_diff(root, "v1.tex", "v2_math.tex")
            self.assertTrue(d_math["math_or_cite_changed"])
            self.assertEqual(d_math["carry_over_eligible"], [])


if __name__ == "__main__":
    unittest.main()
