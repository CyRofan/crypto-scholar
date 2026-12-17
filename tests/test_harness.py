"""Offline protocol regression tests. Synthetic evidence never enters runs/."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import harness
from checks import (
    DOMAIN_PROFILES,
    FINAL,
    LAYERS,
    REFEREES,
    audit_formal_files,
    audit_manuscript_files,
    bound,
    crypto,
    lattice,
    novelty,
    rank,
    scope_spec,
)


def findings():
    return {
        "scope": "两路检索与版本复查后，剩余贡献为较弱假设下的新界",
        "paths": [
            {
                "kind": "transform",
                "source": "S01@1",
                "locator": "v2 定理 3",
                "mapping": "原定理需要比候选更强的前提",
                "result": "blocked",
                "gap": "未保证输入满足完美正确性",
            }
        ],
    }


def topic(key="T01@1", **kwargs):
    item = {
        "id": key,
        "title": "虚构候选",
        "scores": [4, 4, 3, 5, 3, 4],
        "novelty": "clear",
        "risk": False,
        "test": "代入",
        "stop": "已覆盖",
        "file": "topic.md",
    }
    if kwargs.get("novelty", "clear") == "clear":
        item.update(findings())
        item["audit"] = report(f"topic-audit-{key}")
    return {**item, **kwargs}


def report(label):
    return {"context": label, "file": label + ".md", "independent": True}


def audit():
    return {
        **findings(),
        "claim": "C01@1",
        "decision": "clear",
        "file": "audit.md",
        "context": "novelty-auditor",
        "independent": True,
        "sources": ["S01@1"],
        "layers": {k: "合成案例 " + k for k in LAYERS},
    }


def step(label, rid=1):
    who = f"r{rid}-{label}"
    a = {"op": "step", "step": label, "context": who, "file": who + ".md"}
    if not label.endswith(".draft"):
        a.update({"independent": True, "pass": True})
    return a


class Checks(unittest.TestCase):
    def test_scores_v10(self):
        items = rank(
            [
                topic(),
                topic("T02@1", scores=[5] * 6, novelty="covered"),
                topic(
                    "T03@1",
                    scores=[3, 5, 2, 3, 3, 2],
                    risk=True,
                    novelty="unknown",
                    doubt="未知条件",
                ),
                topic("T04@1", scores=[4, 2, 5, 5, 4, 5]),
            ]
        )
        self.assertEqual(
            [(t["id"], t["score"]) for t in items if not t["excluded"]],
            [("T01@1", 77), ("T03@1", 62)],
        )
        self.assertEqual(
            sum(not t["excluded"] for t in rank([topic(f"T{i}@1", risk=i > 5) for i in range(9)])),
            4,
        )
        with self.assertRaises(ValueError):
            rank([topic(scores=[True] * 6)])

    def test_bound_v03(self):
        data = {
            "chain": [
                {"from": "a", "to": "b", "scale": 3, "terms": {"e": 1}},
                {"from": "b", "to": "c", "scale": 1, "terms": {"d": 1}},
            ],
            "goal": {"c": 3, "e": 1},
        }
        self.assertEqual(bound(data)["deficit"], {"d": "3"})
        data["goal"]["d"] = 3
        self.assertTrue(bound(data)["implied_by_coefficients"])
        data["chain"][1]["scale"] = "1/9"
        self.assertEqual(bound(data)["derived"]["c"], "1/3")
        data["chain"][1]["from"] = "b(t+1)"
        with self.assertRaises(ValueError):
            bound(data)

    def test_novelty(self):
        for value in ("unknown", "covered", "partial", "clear"):
            data = dict(audit(), decision=value)
            path = data["paths"][0]
            if value == "covered":
                path.update(result="full")
                del path["gap"]
            elif value == "partial":
                path.update(result="part")
            self.assertEqual(novelty(data)["eligible"], value == "clear")
        with self.assertRaises(ValueError):
            novelty(dict(audit(), layers={}))

    def test_path_decisions(self):
        old = audit()
        del old["paths"]
        self.assertFalse(novelty(old)["eligible"])
        self.assertTrue(novelty(old, replay=True)["eligible"])
        for result in ("full", "open", "part"):
            data = audit()
            path = data["paths"][0]
            path["result"] = result
            if result == "full":
                del path["gap"]
            with self.assertRaises(ValueError):
                novelty(data)
            with self.assertRaises(ValueError):
                rank([topic(paths=[path])])
        with self.assertRaises(ValueError):
            novelty(dict(audit(), sources=["S02@1"]))
        with self.assertRaises(ValueError):
            novelty(dict(audit(), paths=[]))
        with self.assertRaises(ValueError):
            novelty(dict(audit(), decision="covered"))
        old = topic()
        del old["scope"]
        with self.assertRaises(ValueError):
            rank([old], for_offer=True)
        no_audit = topic()
        del no_audit["audit"]
        with self.assertRaises(ValueError):
            rank([no_audit], for_offer=True)
        with self.assertRaises(ValueError):
            rank([topic(audit={"file": "topic.md", "context": "n1", "independent": True})])
        with self.assertRaises(ValueError):
            novelty(dict(audit(), independent=False))

    def test_missing_tail_term(self):
        data = dict(audit(), decision="covered")
        path = data["paths"][0]
        del path["gap"]
        path.update(
            result="full",
            kind="specialization",
            bound={
                "chain": [{"from": "a", "to": "b", "scale": 1, "terms": {"delta": 1, "eps_m": 14}}],
                "goal": {"b": 1, "eps_m": 14},
            },
        )
        with self.assertRaisesRegex(ValueError, "delta"):
            novelty(data)
        path["bound"]["goal"]["delta"] = 1
        self.assertFalse(novelty(data)["eligible"])

    def test_bound_symbolic_dag_and_resources(self):
        # Symbolic chain from docs/novelty-review.md: a <= q*b + eps, b <= c + delta.
        sym = {
            "chain": [
                {"from": "a", "to": "b", "scale": "q", "terms": {"eps": 1}},
                {"from": "b", "to": "c", "scale": 1, "terms": {"delta": 1}},
            ],
            "goal": {"c": "q", "eps": 1},
        }
        res = bound(sym)
        self.assertFalse(res["implied_by_coefficients"])
        self.assertEqual(res["deficit"], {"delta": "q"})
        sym["goal"]["delta"] = "q"
        self.assertTrue(bound(sym)["implied_by_coefficients"])

        # Polynomial expansion with parentheses and rational coefficients.
        poly_req = {
            "chain": [
                {"from": "x", "to": "y", "scale": "(q_H + 1) * (2*q_D + 1/2)", "terms": {}},
            ],
            "goal": {"y": "2*q_D*q_H + 2*q_D + 1/2*q_H + 1/2"},
        }
        poly_res = bound(poly_req)
        self.assertTrue(poly_res["implied_by_coefficients"])
        self.assertEqual(poly_res["derived"]["y"], "2*q_D*q_H + 2*q_D + 1/2*q_H + 1/2")

        # Branching DAG reduction with resource budget tracking.
        dag = {
            "root": "Adv_CCA",
            "steps": [
                {
                    "from": "Adv_CCA",
                    "terms": {"Adv_OW": "2*q_H", "Adv_MAC": 1, "delta": "q_H + 1"},
                    "cost": {"t": "q_H", "q_H": 1},
                },
                {
                    "from": "Adv_OW",
                    "terms": {"Adv_LWE": 1, "eps": 1},
                    "cost": {"t": "q_D"},
                },
            ],
            "goal": {"Adv_LWE": "2*q_H", "Adv_MAC": 1, "delta": "q_H + 1", "eps": "2*q_H"},
            "resources": {
                "initial": {"t": "t_A", "q_H": "q_A"},
                "budget": {"t": "t_A + q_H + q_D", "q_H": "q_A + 1"},
            },
        }
        dag_res = bound(dag)
        self.assertTrue(dag_res["implied_by_coefficients"])
        self.assertTrue(dag_res["resources"]["within_budget"])
        # Exceeding resource budget blocks implied_by_coefficients even when advantage matches.
        dag["resources"]["budget"]["t"] = "t_A + q_H"
        over_res = bound(dag)
        self.assertFalse(over_res["implied_by_coefficients"])
        self.assertFalse(over_res["resources"]["within_budget"])
        self.assertEqual(over_res["resources"]["deficit"], {"t": "q_D"})

        # Check invalid expressions, cycles, and disconnected steps.
        for bad_expr in ("-1", "q - 1", "1/q", "q^0", "(q + 1", "", True, 1.5):
            with self.assertRaises(ValueError):
                bound({"chain": [{"from": "a", "to": "b", "scale": bad_expr, "terms": {}}], "goal": {"b": 1}})
        with self.assertRaises(ValueError):
            bound(
                {
                    "root": "a",
                    "steps": [
                        {"from": "a", "terms": {"b": 1}},
                        {"from": "b", "terms": {"a": 1}},
                    ],
                    "goal": {"c": 1},
                }
            )
        with self.assertRaises(ValueError):
            bound(
                {
                    "root": "a",
                    "steps": [
                        {"from": "a", "terms": {"b": 1}},
                        {"from": "c", "terms": {"d": 1}},
                    ],
                    "goal": {"b": 1},
                }
            )

    def test_lattice_checks(self):
        # ML-KEM-768: n=256, q=3329, k=3, incomplete NTT, pk=1184B, ct=1088B.
        mlkem = lattice(
            {
                "mode": "ring_ntt",
                "n": 256,
                "q": 3329,
                "k": 3,
                "ntt": "incomplete",
                "bit_budget": {
                    "pk_poly": 3,
                    "pk_bits": 12,
                    "seed_bytes": 32,
                    "ct_u_poly": 3,
                    "ct_u_bits": 10,
                    "ct_v_bits": 4,
                },
            }
        )
        self.assertTrue(mlkem["ok"])
        self.assertTrue(mlkem["q_is_prime"])
        self.assertEqual(mlkem["effective_dim"], 768)
        self.assertEqual(mlkem["sizes"], {"pk_bytes": 1184, "ct_bytes": 1088})
        # Same q=3329 fails full negacyclic NTT mod 512.
        bad_ntt = lattice({"mode": "ring_ntt", "n": 256, "q": 3329, "ntt": "negacyclic"})
        self.assertFalse(bad_ntt["ok"])
        self.assertFalse(bad_ntt["ntt_ok"])
        # ML-DSA q=8380417 passes full negacyclic NTT mod 512.
        mldsa = lattice({"mode": "ring_ntt", "n": 256, "q": 8380417, "ntt": "negacyclic"})
        self.assertTrue(mldsa["ok"])
        self.assertTrue(mldsa["ntt_ok"])

        # Gaussian sigma vs s=sqrt(2*pi)*sigma mismatch detection + Banaszczyk tail.
        g_ok = lattice({"mode": "gaussian", "convention": "sigma", "value": 3.2, "dimension": 256, "tail_factor": 2})
        self.assertTrue(g_ok["ok"])
        self.assertLess(g_ok["banaszczyk"]["log2_tail_upper_bound"], -290.0)
        g_mismatch = lattice(
            {
                "mode": "gaussian",
                "convention": "sigma",
                "value": 10,
                "compare_convention": "s",
                "compare_value": 10,
            }
        )
        self.assertFalse(g_mismatch["ok"])
        self.assertIn("√(2π)", g_mismatch["issues"][0])

        # Exact discrete convolution: CBD_2 has mean 0, variance 1; 4 copies has variance 4.
        conv = lattice(
            {
                "mode": "convolution",
                "distribution": {"type": "cbd", "eta": 2},
                "copies": 4,
                "threshold": 4,
                "union_count": 256,
            }
        )
        self.assertTrue(conv["ok"])
        self.assertEqual(conv["mean"], "0")
        self.assertEqual(conv["variance"], "4")
        self.assertEqual(conv["support_range"], [-8, 8])
        self.assertIn("warning", conv["iid_assumption_two_sided"])
        # Custom PMF and uniform distribution.
        uconv = lattice({"mode": "convolution", "distribution": {"type": "uniform", "low": -1, "high": 1}, "copies": 2})
        self.assertEqual(uconv["variance"], "4/3")
        pconv = lattice(
            {
                "mode": "convolution",
                "distribution": {"type": "pmf", "weights": {"-1": "1/4", "0": "1/2", "1": "1/4"}},
                "copies": 2,
            }
        )
        self.assertEqual(pconv["variance"], "1")
        with self.assertRaises(ValueError):
            lattice({"mode": "convolution", "distribution": {"type": "pmf", "weights": {"0": "1/2"}}, "copies": 1})

    def test_scope_spec_and_crypto_checks(self):
        # Broad and fine-grained scope validation.
        broad = scope_spec({"domain": "对称密码分析", "user": "研究对称密码分析方向"})
        self.assertEqual(broad["domain"], "对称密码分析")
        fine = scope_spec(
            {
                "domain": "零知识证明",
                "focus": "折叠方案多实例递归验证",
                "profiles": ["zk", "lattice"],
                "constraints": "聚焦理论证明，不做 GPU 工程优化",
                "checklists": ["核对 Schwartz-Zippel 域大小", "核对跨步范数增长"],
                "user": "聚焦折叠方案多实例递归验证",
            }
        )
        self.assertEqual(fine["profiles"], ["zk", "lattice"])
        self.assertIn("zk", DOMAIN_PROFILES)
        with self.assertRaises(ValueError):
            scope_spec({"domain": "零知识证明", "profiles": ["unknown-profile"], "user": "x"})
        with self.assertRaises(ValueError):
            scope_spec({"domain": "零知识证明", "profiles": [], "user": "x"})

        # field_group: Goldilocks prime (2^64 - 2^32 + 1) has exact 2-adicity 32.
        fg_ok = crypto(
            {
                "mode": "field_group",
                "modulus": 18446744069414584321,
                "two_adicity": 32,
                "require_prime": True,
            }
        )
        self.assertTrue(fg_ok["ok"])
        self.assertTrue(fg_ok["modulus_is_prime"])
        self.assertEqual(fg_ok["modulus_two_adicity"], 32)
        self.assertTrue(fg_ok["two_adicity_ok"])

        # field_group failure: insufficient 2-adicity & bad cofactor & composite order.
        fg_bad = crypto(
            {
                "mode": "field_group",
                "modulus": 17,
                "order": 15,
                "cofactor": 2,
                "group_size": 32,
                "two_adicity": 8,
                "target_bits": 128,
            }
        )
        self.assertFalse(fg_bad["ok"])
        joined = "\n".join(fg_bad["issues"])
        self.assertIn("Pohlig-Hellman", joined)
        self.assertIn("整除", joined)
        self.assertIn("2-adic", joined)
        self.assertIn("低于目标", joined)

        # birthday & sponge checks.
        b_ok = crypto(
            {
                "mode": "birthday",
                "domain_bits": 256,
                "queries": "2^64",
                "target_bits": 128,
                "sponge_capacity_bits": 256,
            }
        )
        self.assertTrue(b_ok["ok"])
        self.assertEqual(b_ok["sponge"]["generic_security_bits"], 128.0)

        b_bad = crypto(
            {
                "mode": "birthday",
                "domain_bits": 128,
                "queries_log2": 64,
                "target_bits": 64,
                "sponge_capacity_bits": 128,
            }
        )
        self.assertFalse(b_bad["ok"])
        self.assertTrue(any("生日" in msg for msg in b_bad["issues"]))
        self.assertTrue(any("海绵" in msg for msg in b_bad["issues"]))

        # soundness checks: Schwartz-Zippel + parallel repetition + Fiat-Shamir.
        s_ok = crypto(
            {
                "mode": "soundness",
                "components": [
                    {"name": "sumcheck", "degree": 3, "field_size": "2^128", "multiplier": 20},
                    {"name": "fri", "probability": "1/2", "repetitions": 128},
                ],
                "fiat_shamir_queries": "2^32",
                "target_bits": 80,
            }
        )
        self.assertTrue(s_ok["ok"])
        self.assertLessEqual(s_ok["fiat_shamir_soundness"]["log2"], -80.0)

        s_bad = crypto(
            {
                "mode": "soundness",
                "components": [{"name": "small_field", "degree": 4, "field_size": "2^32"}],
                "fiat_shamir_queries": "2^16",
                "target_bits": 40,
            }
        )
        self.assertFalse(s_bad["ok"])
        self.assertTrue(any("可靠性误差" in msg for msg in s_bad["issues"]))
        with self.assertRaises(ValueError):
            crypto({"mode": "unknown"})

    def test_screen_distinguishes_models_and_reuses_probes(self):
        probe = dict(mode="game_sweep",
                     games=[dict({"from": "A"}, to="B", kind="statistical", delta="2^-90")],
                     cases=[dict(id="128", substitutions={}, target_bits=128)])
        a = dict(id="A", goal="G01", model="ROM", assumptions="PRF",
                 method="hybrid", test="loss", probe=probe)
        result = harness.screen_routes({"routes": [
            a, dict(a, id="B"), dict(a, id="C", model="QROM"),
            dict(a, id="D", probe=dict(probe, cases=[dict(id="80", substitutions={}, target_bits=80)])),
        ]})
        self.assertEqual(result["distinct_probes"], 2)
        rows = result["routes"]
        self.assertEqual(rows["B"], {"action": "merge", "into": "A"})
        self.assertEqual(rows["C"], {"action": "inspect", "probe_owner": "A"})
        self.assertEqual(rows["D"]["action"], "explore")
        with self.assertRaises(ValueError):
            harness.screen_routes({"routes": [a, a]})

    def test_game_sweep(self):
        games = [{"from": "G0", "to": "G1", "kind": "statistical", "delta": "q / 2^128"}]
        cases = [
            {"id": name, "substitutions": subs, "target_bits": 128}
            for name, subs in (("equal", {"q": 1}), ("near", {"q": 1.000001}),
                               ("trivial", {"q": "2^128"}), ("missing", {}))
        ]
        req = dict(mode="game_sweep", games=games, cases=cases)
        result = crypto(req)
        self.assertFalse(result["ok"])
        self.assertTrue(result["cases"]["trivial"]["vacuous"])
        self.assertNotIn("hops", result)
        for case in cases:
            row = result["cases"][case["id"]]
            self.assertEqual(row["ok"], case["id"] == "equal")
            single = crypto(dict(mode="game_hop", games=games, target_bits=128,
                                 substitutions=case["substitutions"]))
            self.assertEqual(row, {k: single[k] for k in row})
        self.assertTrue(crypto(dict(req, cases=cases[:1]))["ok"])
        for invalid in ([], cases * 2, [{}]):
            with self.assertRaises(ValueError):
                crypto(dict(req, cases=invalid))

    def test_renyi_does_not_round_before_composition(self):
        chain = [{"from": "G0", "to": "G1", "kind": "renyi",
                  "renyi_order": 2, "renyi_log2": 0.0000004}]
        result = crypto(dict(mode="game_hop", games=chain, final_advantage="2^-256",
                             target_bits=128))
        self.assertFalse(result["ok"])
        self.assertGreater(result["concrete_advantage"], 2 ** -128)

    def test_crypto_renyi_and_game_hop(self):
        # Rényi divergence with Gaussian shift optimum and security-bit degradation.
        r_ok = crypto(
            {
                "mode": "renyi",
                "order": 16,
                "samples": "2^20",
                "gaussian_shift": {"shift_norm": 1, "sigma": 1024},
                "base_bits": 128,
                "target_bits": 100,
            }
        )
        self.assertTrue(r_ok["ok"])
        self.assertFalse(r_ok["vacuous"])
        self.assertGreater(r_ok["effective_security_bits"], 100.0)
        self.assertIn("optimal_order", r_ok["gaussian_shift_optimum"])

        # Vacuous Rényi bound detection when divergence overwhelms base_bits.
        r_vac = crypto(
            {
                "mode": "renyi",
                "order": 4,
                "samples": 200,
                "log2_divergence": 1.0,
                "base_bits": 128,
                "target_bits": 80,
            }
        )
        self.assertFalse(r_vac["ok"])
        self.assertTrue(r_vac["vacuous"])
        self.assertEqual(r_vac["effective_security_bits"], 0.0)
        for bad_renyi in (
            {"mode": "renyi", "order": 1, "samples": 1, "divergence": 2, "base_bits": 128},
            {"mode": "renyi", "order": 4, "samples": 1, "divergence": 0.5, "base_bits": 128},
            {"mode": "renyi", "order": 4, "samples": 1, "base_bits": 128},
        ):
            with self.assertRaises(ValueError):
                crypto(bad_renyi)

        # Mixed game-hop chain: identical_until_bad + QROM O2H + Rényi + computational + resources.
        gh_req = {
            "mode": "game_hop",
            "games": [
                {
                    "from": "G0",
                    "to": "G1",
                    "kind": "identical_until_bad",
                    "bad_event": "hash_collision",
                    "delta": "q_H^2 / 2^256",
                    "cost": {"t": "q_H"},
                },
                {
                    "from": "G1",
                    "to": "G2",
                    "kind": "qrom_o2h",
                    "o2h_variant": "semi_classical",
                    "queries": "q_H",
                    "extract_bound": "eps_ow",
                },
                {
                    "from": "G2",
                    "to": "G3",
                    "kind": "renyi",
                    "renyi_order": 16,
                    "renyi_log2": 0.0001,
                    "samples": "2^10",
                },
                {
                    "from": "G3",
                    "to": "G4",
                    "kind": "computational",
                    "assumption": "MLWE",
                    "delta": "eps_mlwe",
                },
            ],
            "final_advantage": 0,
            "substitutions": {"q_H": "2^40", "eps_ow": "2^-200", "eps_mlwe": "2^-160"},
            "target_bits": 70,
            "resources": {"initial": {"t": "t_A"}, "budget": {"t": "t_A + q_H"}},
        }
        gh_ok = crypto(gh_req)
        self.assertTrue(gh_ok["ok"], gh_ok["issues"])
        self.assertFalse(gh_ok["vacuous"])
        self.assertTrue(gh_ok["has_non_additive_hops"])
        self.assertEqual(gh_ok["assumptions"], ["MLWE"])
        self.assertTrue(gh_ok["resources"]["within_budget"])

        # Concrete vacuous bound caught (standard O2H 2*q*sqrt(eps) >= 1 when q is huge).
        gh_vac = crypto(
            {
                "mode": "game_hop",
                "games": [
                    {
                        "from": "G0",
                        "to": "G1",
                        "kind": "qrom_o2h",
                        "o2h_variant": "standard",
                        "queries": "2^64",
                        "extract_bound": "2^-100",
                    }
                ],
                "target_bits": 80,
            }
        )
        self.assertFalse(gh_vac["ok"])
        self.assertTrue(gh_vac["vacuous"])

        # Structural errors rejected: broken chain, cycle, non-zero identical, missing bad_event.
        for bad_gh in (
            {
                "mode": "game_hop",
                "games": [
                    {"from": "G0", "to": "G1", "kind": "identical"},
                    {"from": "G2", "to": "G3", "kind": "identical"},
                ],
            },
            {
                "mode": "game_hop",
                "games": [
                    {"from": "G0", "to": "G1", "kind": "identical"},
                    {"from": "G1", "to": "G0", "kind": "identical"},
                ],
            },
            {
                "mode": "game_hop",
                "games": [{"from": "G0", "to": "G1", "kind": "identical", "delta": 1}],
            },
            {
                "mode": "game_hop",
                "games": [{"from": "G0", "to": "G1", "kind": "identical_until_bad", "delta": "2^-128"}],
            },
        ):
            with self.assertRaises(ValueError):
                crypto(bad_gh)

    def test_formal_audit_and_manuscript_required_claims(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td).resolve()
            # Lean 4 file with nested block comments containing 'sorry' must pass; axioms and native_decide reported.
            (root / "ok.lean").write_text(
                "/- outer /- sorry -/ still comment -/\n"
                "-- line comment with admit and unsafe\n"
                "axiom lwe_hard : Prop\n"
                "theorem main : True := by\n"
                "  have s := \"sorry inside string\"\n"
                "  trivial\n"
                "example : 1 + 1 = 2 := by native_decide\n",
                encoding="utf-8",
            )
            res_ok = audit_formal_files(root, ["ok.lean"])
            self.assertTrue(res_ok["ok"], res_ok)
            self.assertEqual([a["name"] for a in res_ok["axioms"]], ["lwe_hard"])
            self.assertTrue(any("native_decide" in w for w in res_ok["warnings"]))

            # Lean 4 file with real sorry and EasyCrypt file with real admit must fail.
            (root / "bad.lean").write_text("theorem bad : False := by sorry\n", encoding="utf-8")
            (root / "ok.ec").write_text("(* admit inside comment *)\naxiom ec_ax : bool.\n", encoding="utf-8")
            (root / "bad.ec").write_text("lemma l : true. proof. admit. qed.\n", encoding="utf-8")
            (root / "proto.spthy").write_text(
                "/* TODO in comment */\nrestriction unique_id: \"All x #i #j. A(x)@#i & A(x)@#j ==> #i = #j\"\n",
                encoding="utf-8",
            )
            self.assertFalse(audit_formal_files(root, ["bad.lean"])["ok"])
            self.assertTrue(audit_formal_files(root, ["ok.ec", "proto.spthy"])["ok"])
            self.assertFalse(audit_formal_files(root, ["bad.ec"])["ok"])
            with self.assertRaises(ValueError):
                audit_formal_files(root, ["unsupported.py"])

            # Manuscript audit catches TBD/[citation needed] and missing required_claims in claims_map.
            (root / "paper.tex").write_text(
                "\\documentclass{article}\n\\author{Anonymous}\n\\begin{document}\n"
                "\\section{Introduction}\\label{thm:c1}\nResult [citation needed].\n\\end{document}\n",
                encoding="utf-8",
            )
            m_res = audit_manuscript_files(
                root,
                "paper.tex",
                claims_map=[{"node": "C01@1", "label": "thm:c1"}],
                required_claims=["C01@1", "C02@1"],
            )
            self.assertFalse(m_res["ok"])
            self.assertTrue(any("citation needed" in msg for msg in m_res["issues"]))
            self.assertTrue(any("C02@1" in msg for msg in m_res["issues"]))


class Project(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.name = "演练"
        self.root = self.base / self.name
        self.rev = harness.make(self.base, self.name)["rev"]

    def read(self, mode="status"):
        return harness.execute(self.base, self.name, mode)

    def put(self, path):
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        if not file.exists():
            file.write_text(("%PDF-1.4\n" if path.endswith(".pdf") else "") + "合成 " + path)

    def commit(self, *actions, approved=()):
        def prepare(obj):
            if isinstance(obj, list):
                for item in obj:
                    prepare(item)
            if isinstance(obj, dict):
                for k, v in obj.items():
                    if isinstance(v, str) and k in ("analysis", "notation", "template", "candidates", "file", "source", "pdf"):
                        self.put(v)
                    elif k == "raw":
                        for path in v:
                            self.put(path)
                    else:
                        prepare(v)

        expanded = []
        for a in actions:
            if a["op"] == "subgoal" and a.get("status")=="verified" and "locator" not in a:
                a = dict(a,locator="synthetic section 1")
            if a["op"] == "offer":
                for item in a["topics"]:
                    key = item["id"]
                    if key not in self.read()["state"].get("drafts",{}):
                        expanded.append(dict(op="topic_draft",id=key,title=item["title"],file=item["file"],
                                             author="scout",perspective="problem"))
                        expanded.append(dict(op="significance",target=key,report=report("value-"+key),
                                             confidence="medium"))
            if a["op"] == "review" and not a["cleared"] and "issues" not in a:
                a = dict(a,issues=[dict(id="I1",location="p1",severity="major",resolution="")])
            if a["op"] == "write" and "venue" not in a:
                for key in a["claims"]:
                    if key not in self.read()["state"].get("significance",{}):
                        expanded.append(dict(op="significance",target=key,report=report("value-"+key),
                                             confidence="medium"))
                v = str(self.rev)
                policy = dict(kind="internal", identity=a["target"], track="report", stage="draft",
                              deadline="rolling", rules=dict(fallback="no venue"), pages=12,
                              sections=[], anonymous=True, **{"class": "article"})
                expanded.append(dict(op="venue_lock", version=v, policy=policy, file=a["file"],
                                     claims=a["claims"], template="template.md", candidates="options.md",
                                     author="analyst", report=report("policy-"+v)))
                expanded.append(dict(op="outline", version=v, venue=v, author="designer", file="outline.md",
                                     analysis="style.md", notation="notation.md", sections=[
                                         dict(title="Introduction", pages=2, claims=a["claims"],
                                              required=True, rules=["fallback"])]))
                expanded.append(dict(op="outline_review", version=v, approved=True, report=report("reader-"+v)))
                a = dict(a, venue=v, outline=v)
            if a["op"] == "manuscript":
                from paper_fixture import paper
                pre = dict(a, op="preflight", log=str(Path(a["source"]).with_suffix(".log")),
                           mapping=a["source"]+".json", editor="editor", visual=report("visual-"+a["id"]))
                paper(self.root,pre,self.read()["state"]["writing"]["claims"])
                pre["edits"]="edits-"+a["id"]+".md"
                self.put(pre["edits"])
                expanded.append(pre)
            if a["op"] == "finish":
                a = dict(a, assessment=dict(technical="conditional", novelty="limited", experiments="none",
                                             formal="none", risks=["synthetic"]), summary="summary.md",
                         disclosure="disclosure.md", policy_review="policy.md", responses="responses.md")
                for k in ("summary","disclosure","policy_review","responses"):
                    self.put(a[k])
            expanded.append(a)
        actions = expanded
        prepare(list(actions))
        result = harness.execute(self.base, self.name, "apply", self.rev, list(actions),approved=approved)
        self.rev = result["rev"]
        return result

    def reject(self, *actions):
        before = (self.root / harness.JOURNAL).read_bytes()
        with self.assertRaises(ValueError):
            self.commit(*actions)
        self.assertEqual((self.root / harness.JOURNAL).read_bytes(), before)

    def register_source(self, key="S01@1", file="source.md"):
        self.commit(
            {
                "op": "register",
                "id": key,
                "deps": [],
                "file": file,
                "location": "定理 1",
            }
        )

    def select(self):
        self.register_source()
        self.commit({"op": "offer", "topics": [topic()]})
        self.commit(
            {
                "op": "select",
                "topic": "T01@1",
                "user": "选择 T01",
                "commitment": "紧致性",
                "target": "模拟目标",
            }
        )

    def one_round(self, rid=1, progress=True, passed=True):
        actions = [{"op": "begin", "routes": {"A": f"C0{rid}@1"}}]
        if rid > 2:
            actions[0].update(diagnosis="同一障碍", test="新测试")
        actions += [step(label, rid) for label in ("A.draft", "A.proof", "A.adversary", "cross")]
        actions[-1]["pass"] = passed
        actions.append({"op": "close", "file": f"summary{rid}.md", "progress": progress})
        return self.commit(*actions)

    def claim(self):
        return {
            "op": "register",
            "id": "C01@1",
            "file": "r1-A.draft.md",
            "deps": ["L03@2"],
            "round": "R001",
            "route": "A",
            "novelty": audit(),
            "performance": False,
            "covers": [self.read()["state"]["selection"]["commitment"]],
        }

    def sources(self):
        if "S01@1" not in self.read()["state"]["nodes"]:
            self.register_source()
        self.commit(
            {
                "op": "register",
                "id": "L03@2",
                "deps": ["S01@1"],
                "file": "lemma.md",
                "author": "first",
                "verification": report("second"),
            }
        )

    def writing(self):
        self.select()
        self.one_round()
        self.sources()
        self.commit(
            self.claim(), {"op": "write", "claims": ["C01@1"], "file": "cfp.md", "target": "模拟"}
        )

    def manuscript(self, version):
        self.commit(
            {
                "op": "manuscript",
                "id": f"M01@{version}",
                "author": "writer",
                "pdf": f"v{version}.pdf",
                "source": f"v{version}.tex",
            }
        )

    def test_selection_and_atomicity(self):
        self.reject({"op": "begin", "routes": {"A": "C01@1"}})
        self.reject(
            {"op": "offer", "topics": [topic()]},
            {
                "op": "select",
                "topic": "T02@1",
                "user": "未推荐",
                "commitment": "目标",
                "target": "临时",
            },
        )
        self.select()
        self.reject({"op": "begin", "routes": {"A": "C01@1", "B": "C02@1", "C": "C03@1"}})
        self.reject({"op": "new-batch", "user": "继续"})
        self.reject({"op": "begin", "routes": {"A": "C01@1"}}, step("A.proof"))

    def test_legacy_offer_replays_but_cannot_be_reselected(self):
        item = topic()
        del item["scope"], item["paths"], item["audit"]
        action = {"op": "offer", "topics": [item]}
        self.reject(action)
        file = self.root / harness.JOURNAL
        log = json.loads(file.read_text())
        event = {
            "rev": 1,
            "action": action,
            "files": {"topic.md": harness.evidence(self.root, "topic.md")},
            "prev": log["tip"],
            "time": harness.stamp(),
        }
        log.update(events=[event], tip=harness.checksum(event))
        file.write_text(harness.encode(log))
        self.rev = 1
        harness.execute(self.base, self.name, "sync", at=1)
        result = self.read("verify")
        self.assertTrue(result["ok"])
        self.assertEqual(result["legacy_coverage"], ["T01@1"])
        self.reject(
            {
                "op": "select",
                "topic": "T01@1",
                "user": "选旧题",
                "commitment": "目标",
                "target": "期刊",
            }
        )
        self.commit({"op": "register", "id": "S01@1", "deps": [], "file": "source.md", "location": "定理 1"})
        self.commit({"op": "offer", "topics": [topic("T01@2", file="new.md")]})
        self.assertNotIn("legacy_coverage", self.read())

    def test_frozen_offer_and_rank_round_trip(self):
        self.register_source()
        items = rank([topic(), topic("T02@1", novelty="covered", file="covered.md")])
        for item in items:
            item.update(score=99, excluded="")
        self.commit({"op": "offer", "topics": items})
        topics = self.read()["state"]["topics"]
        self.assertEqual(topics[0]["score"], 77)
        self.assertTrue(topics[1]["excluded"])
        self.commit({"op": "offer", "topics": [topic()]})
        changed = {"title": "改题", "file": "changed.md"}
        self.reject({"op": "offer", "topics": [topic(**changed)]})
        self.commit({"op": "offer", "topics": [topic("T01@2", **changed)]})
        self.reject(
            {
                "op": "select",
                "topic": "T01@1",
                "user": "旧选题",
                "commitment": "目标",
                "target": "期刊",
            }
        )

    def test_risk_reselection_cannot_reset_doubt(self):
        offer = {"op": "offer", "topics": [topic(novelty="unknown", risk=True, doubt="未读附录")]}
        pick = {
            "op": "select",
            "topic": "T01@1",
            "user": "选原题",
            "commitment": "同题",
            "target": "模拟",
            "question": "Q01",
        }
        self.commit(offer, pick)
        self.one_round()
        self.commit({"op": "reselect", "reason": "核心疑点"}, offer, pick)
        self.assertEqual(self.read()["phase"], "暂停")
        self.reject({"op": "resume"})

    def test_recover_v06(self):
        self.select()
        for rid in (1, 2, 3):
            self.one_round(rid)
        self.commit({"op": "new-batch", "user": "继续"})
        self.one_round(4)
        self.commit(
            {"op": "issue", "id": "Q01", "detail": "缺原文"},
            {"op": "begin", "routes": {"A": "C05@1", "B": "C06@1"}},
            step("A.draft", 5),
            step("A.proof", 5),
            step("B.draft", 5),
            {"op": "note", "text": "保留 L03。D02 已排除"},
            {"op": "pause", "reason": "换端"},
        )
        self.assertEqual(self.read()["remaining"], 1)
        self.commit({"op": "resume"})
        self.reject(step("A.proof", 5))
        self.assertIn("B.proof", self.read()["next"])
        self.commit(
            step("B.proof", 5),
            step("A.adversary", 5),
            step("B.adversary", 5),
            step("cross", 5),
            {"op": "close", "progress": True, "file": "report5.md"},
        )
        self.assertEqual(self.read()["phase"], "暂停")
        self.reject({"op": "resume"})
        self.reject({"op": "begin", "routes": {"A": "C07@1"}})
        self.commit(
            {
                "op": "resolve",
                "id": "Q01",
                "file": "answer.md",
                "context": "novelty-q1",
                "independent": True,
            },
            {"op": "resume"},
        )
        self.assertEqual(self.read()["remaining"], 1)
        self.assertEqual(self.read()["total"], 5)
        self.assertEqual(self.read()["state"]["questions"]["Q01"]["round"], "R005")

    def test_conditional_roles_and_dependency_order(self):
        self.select()
        def roles():
            return [t["role"] for t in harness.plan(self.base, self.name)["tasks"]]
        self.assertEqual(roles(), ["coordinator"])
        self.sources()
        self.assertEqual(roles(), ["summarizer"])
        self.register_source("S02@1", "unrelated.md")
        self.commit({"op": "begin", "routes": {"A": "C01@1"}})
        self.reject(dict(step("A.draft"), deps=["L00@1"]))
        self.commit(dict(step("A.draft"), deps=["L03@2"]))
        for role in ("proof", "adversary", "cross"):
            packet = harness.pack(self.base, self.name, role, route="A")
            self.assertEqual(packet["context"]["dependency_files"],
                             {"L03@2": "lemma.md", "S01@1": "source.md"})
            self.assertNotIn("unrelated.md", packet["allowed_files"])
        self.commit(step("A.proof"), step("A.adversary"), step("cross"))
        self.assertEqual(roles(), ["ledger", "novelty"])
        self.commit({"op": "close", "file": "closed.md", "progress": True})
        self.reject(dict(self.claim(), deps=[]))
        self.commit(self.claim())
        self.assertTrue(self.read("verify")["ok"])
        self.commit({"op": "withdraw", "id": "S01@1", "reason": "更正"})
        with self.assertRaisesRegex(ValueError,"必要依赖已撤回"):
            harness.pack(self.base,self.name,"proof",round_id="R001",route="A")
        self.assertIn("withdrawn", self.read()["state"]["nodes"]["C01@1"])

    def test_three_rounds_and_stall(self):
        self.select()
        self.one_round(1, False)
        self.one_round(2, False)
        self.reject({"op": "begin", "routes": {"A": "C03@1"}})
        self.one_round(3)
        self.reject({"op": "begin", "routes": {"A": "C04@1"}})
        self.commit({"op": "new-batch", "user": "继续"})
        self.assertEqual(self.read()["remaining"], 3)

    def test_rejected_cross_or_abort(self):
        self.select()
        self.sources()
        self.one_round(passed=False)
        self.reject(self.claim())
        self.commit(
            {"op": "begin", "routes": {"A": "C02@1"}},
            {"op": "abort", "reason": "路线无效", "file": "abort.md"},
        )
        self.reject(dict(self.claim(), round="R002"))
        self.assertEqual(self.read()["remaining"], 1)

    def test_claim_gates(self):
        self.select()
        self.sources()
        self.one_round()
        self.reject(dict(self.claim(), novelty=dict(audit(), decision="unknown")))
        self.reject(dict(self.claim(), novelty=dict(audit(), claim="C02@1")))
        self.reject(dict(self.claim(), performance=True))
        self.reject(dict(self.claim(), file="another.md"))
        self.reject(dict(self.claim(), deps=["L03@1"]))
        self.commit(
            {
                "op": "register",
                "id": "X01@1",
                "deps": [],
                "author": "experimenter",
                "file": "measurement.md",
                "reproduction": report("rerun"),
                "raw": ["raw.csv"],
            }
        )
        self.commit(dict(self.claim(), performance=True, deps=["X01@1"]))

    def test_review_and_withdraw_v07_v08(self):
        self.writing()
        self.manuscript(1)
        finish = {
            "op": "finish",
            "id": "M01@1",
            "checks": dict.fromkeys(FINAL, True),
            "report": report("audit-context"),
        }
        self.reject(finish)
        for role in REFEREES:
            rev = {
                "op": "review",
                "role": role,
                "id": "M01@1",
                "cleared": True,
                "report": report(role),
            }
            self.reject(dict(rev, report=report("writer")))
            if role != REFEREES[0]:
                self.reject(dict(rev, report=report(REFEREES[0])))
            self.commit(rev)
        self.reject(dict(finish, checks=dict(finish["checks"], disclosure=False)))
        self.commit(finish)
        self.assertEqual(self.read()["phase"], "待作者审核")
        self.assertEqual(harness.package(self.base,self.name,self.base/"export")["eligibility"],"internal-only")
        self.commit({"op": "withdraw", "id": "S01@1", "reason": "勘误"})
        result = self.read()
        self.assertEqual(result["phase"], "研究")
        nodes = result["state"]["nodes"]
        for key in ("S01@1", "L03@2", "C01@1", "M01@1"):
            self.assertIn("withdrawn", nodes[key])
        self.reject({"op": "write", "claims": ["C01@1"], "file": "cfp.md", "target": "模拟"})

    def test_revisions(self):
        self.writing()
        for version in (1, 2):
            self.manuscript(version)
            revision = {
                "op": "review",
                "id": f"M01@{version}",
                "role": "fit",
                "report": report("fit"),
                "cleared": False,
            }
            if version == 1:
                self.commit(revision)
            else:
                self.reject(revision)
            self.commit({"op": "revise", "reason": "措辞"})
        self.manuscript(3)
        self.reject({"op": "revise", "reason": "又改"})
        self.reject(
            {"op": "review", "role": "fit", "id": "M01@1", "cleared": True, "report": report("fit")}
        )

    def test_corruption_sync_and_hash(self):
        self.select()
        view = self.root / harness.VIEW
        view.write_text("用户笔记")
        self.assertFalse(self.read("verify")["ok"])
        self.reject({"op": "note", "text": "新交接"})
        harness.execute(self.base, self.name, "sync", at=self.rev)
        self.assertEqual(next(self.root.glob("STATE-backup-*")).read_text(), "用户笔记")
        self.assertTrue(self.read("verify")["ok"])
        (self.root / "topic.md").write_text("意外变更")
        self.assertFalse(self.read("verify")["ok"])
        self.reject({"op": "note", "text": "错误推进"})
        file = self.root / harness.JOURNAL
        journal = json.loads(file.read_text())
        journal["events"][-1]["action"]["user"] = "意外更改"
        file.write_text(json.dumps(journal))
        with self.assertRaises(ValueError):
            self.read()

    def test_paths_and_conflicts(self):
        with self.assertRaises(FileExistsError):
            harness.make(self.base, self.name)
        with self.assertRaises(ValueError):
            harness.make(self.base, "../oops")
        self.register_source()
        (self.root / "topic.md").symlink_to(self.root / "STATE.md")
        self.reject({"op": "offer", "topics": [topic()]})
        with self.assertRaises(ValueError):
            harness.execute(self.base, self.name, "apply", 99, [{"op": "note", "text": "旧"}])
        with self.assertRaises(ValueError):
            harness.evidence(self.root, "../external")
        self.assertEqual(self.read()["rev"], 1)

    def test_command_line(self):
        def run(*args, data=""):
            return subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(ROOT / "tools/harness.py"),
                    "--root",
                    str(self.base),
                    *args,
                ],
                input=data,
                check=False,
                text=True,
                capture_output=True,
            )

        self.assertEqual(json.loads(run("list").stdout)["projects"], [self.name])
        self.assertEqual(
            run("apply", self.name, "--at", "0", data='{"op":"pause","op":"end"}').returncode, 2
        )
        self.assertEqual(
            run("apply", self.name, "--at", "0", data='{"op":"note","text":"进度"}').returncode, 0
        )
        self.assertEqual(json.loads(run("verify", self.name).stdout)["rev"], 1)

        data = '{"op":"note","text":"SECRET"}'
        receipt = json.loads(run("apply", self.name, "--at", "1", "--plan", data=data).stdout)
        self.assertEqual(receipt.pop("evidence"), 0)
        self.assertEqual(receipt, harness.plan(self.base, self.name))
        self.assertNotIn("SECRET", str(receipt))
        self.assertEqual(run("apply", self.name, "--at", "1", "--plan", data=data).returncode, 2)
        self.assertEqual(self.read()["rev"], 2)

    def test_two_writers_and_read_only_checks(self):
        cmd = [
            sys.executable,
            "-B",
            str(ROOT / "tools/harness.py"),
            "--root",
            str(self.base),
            "apply",
            self.name,
            "--at",
            "0",
        ]
        workers = [
            subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            for _ in range(2)
        ]
        for i, worker in enumerate(workers):
            worker.stdin.write(json.dumps({"op": "note", "text": str(i)}))
            worker.stdin.close()
            worker.stdin = None
        outputs = [worker.communicate(timeout=20) for worker in workers]
        self.assertEqual(sorted(worker.returncode for worker in workers), [0, 2], outputs)

        def snapshot():
            return {
                p.name: (p.read_bytes(), p.stat().st_mtime_ns)
                for p in self.root.iterdir()
                if p.is_file()
            }

        before = snapshot()
        self.assertEqual(self.read()["rev"], 1)
        self.assertTrue(self.read("verify")["ok"])
        self.assertEqual(before, snapshot())

    def test_init_folders_and_json_evidence(self):
        for folder in (
            "topics",
            "sources",
            "proofs",
            "dead-ends",
            "novelty",
            "rounds",
            "experiments",
            "venue",
            "paper",
            "reviews",
        ):
            self.assertTrue((self.root / folder).is_dir(), folder)
        good = self.root / "novelty" / "ok.json"
        good.write_text('{"a": 1}\n', encoding="utf-8")
        self.assertEqual(len(harness.evidence(self.root, "novelty/ok.json")), 64)
        bad = self.root / "novelty" / "bad.json"
        bad.write_text("{broken", encoding="utf-8")
        with self.assertRaises(ValueError):
            harness.evidence(self.root, "novelty/bad.json")
        dup = self.root / "novelty" / "dup.json"
        dup.write_text('{"a": 1, "a": 2}', encoding="utf-8")
        with self.assertRaises(ValueError):
            harness.evidence(self.root, "novelty/dup.json")

    def test_offer_source_and_audit_gates(self):
        # Offer fails before S01@1 is registered.
        self.reject({"op": "offer", "topics": [topic()]})
        self.register_source()
        no_audit = topic()
        del no_audit["audit"]
        self.reject({"op": "offer", "topics": [no_audit]})
        self.commit({"op": "offer", "topics": [topic()]})
        # S02@1 can also be registered while in choose phase.
        self.register_source("S02@1", "source2.md")
        # Withdrawing S01@1 blocks selecting T01@1.
        self.commit({"op": "withdraw", "id": "S01@1", "reason": "勘误"})
        self.reject(
            {
                "op": "select",
                "topic": "T01@1",
                "user": "选择 T01",
                "commitment": "紧致性",
                "target": "模拟",
            }
        )

    def test_dead_end_and_per_route_cross(self):
        self.select()
        self.sources()
        # Duplicate claim IDs within the same round are rejected.
        self.reject({"op": "begin", "routes": {"A": "C01@1", "B": "C01@1"}})
        # Route B declared dead_end skips B.proof/B.adversary while A proceeds.
        self.commit(
            {"op": "begin", "routes": {"A": "C01@1", "B": "C02@1"}},
            step("A.draft", 1),
            step("A.proof", 1),
            step("A.adversary", 1),
            {"op": "step", "step": "B.draft", "context": "r1-B.draft", "file": "r1-B.draft.md", "status": "dead_end"},
        )
        self.reject(step("B.proof", 1))
        self.reject(
            {
                "op": "step",
                "step": "cross",
                "context": "r1-cross",
                "file": "r1-cross.md",
                "independent": True,
                "pass": True,
                "verdicts": {"A": True},
            }
        )
        self.reject(
            {
                "op": "step",
                "step": "cross",
                "context": "r1-cross",
                "file": "r1-cross.md",
                "independent": True,
                "verdicts": {"A": True, "B": False},
            }
        )
        self.commit(
            {
                "op": "step",
                "step": "cross",
                "context": "r1-cross",
                "file": "r1-cross.md",
                "independent": True,
                "verdicts": {"A": True},
            },
            {"op": "close", "file": "r1-close.md", "progress": True},
        )
        self.commit(self.claim())
        self.reject(
            dict(
                self.claim(),
                id="C02@1",
                route="B",
                file="r1-B.draft.md",
                novelty=dict(audit(), claim="C02@1", file="audit2.md"),
            )
        )
        # Historical claim ID C02@1 cannot be reused in R002 without version bump.
        self.reject({"op": "begin", "routes": {"A": "C02@1"}})
        # Dual candidate routes with split cross verdicts: A passes, B fails.
        self.commit(
            {"op": "begin", "routes": {"A": "C02@2", "B": "C03@1"}},
            step("A.draft", 2),
            step("A.proof", 2),
            step("A.adversary", 2),
            step("B.draft", 2),
            step("B.proof", 2),
            step("B.adversary", 2),
            {
                "op": "step",
                "step": "cross",
                "context": "r2-cross",
                "file": "r2-cross.md",
                "independent": True,
                "verdicts": {"A": True, "B": False},
            },
            {"op": "close", "file": "r2-close.md", "progress": True},
        )
        self.commit(
            dict(
                self.claim(),
                id="C02@2",
                round="R002",
                route="A",
                file="r2-A.draft.md",
                novelty=dict(audit(), claim="C02@2", file="audit-c02.md"),
            )
        )
        self.reject(
            dict(
                self.claim(),
                id="C03@1",
                round="R002",
                route="B",
                file="r2-B.draft.md",
                novelty=dict(audit(), claim="C03@1", file="audit-c03.md"),
            )
        )
        # All routes dead_end skips cross and closes directly.
        self.commit(
            {"op": "begin", "routes": {"A": "C04@1"}},
            {"op": "step", "step": "A.draft", "context": "r3-A.draft", "file": "r3-A.draft.md", "status": "dead_end"},
        )
        self.reject(step("cross", 3))
        self.commit({"op": "close", "file": "r3-close.md", "progress": False})

    def test_isolation_on_claim_resolve_review_finish(self):
        self.select()
        self.sources()
        self.commit({"op": "issue", "id": "Q01", "detail": "缺原文附录"})
        self.one_round(1)
        # resolve requires independent context, distinct from draft author and draft file.
        self.reject({"op": "resolve", "id": "Q01", "file": "q1.md"})
        self.reject(
            {
                "op": "resolve",
                "id": "Q01",
                "file": "q1.md",
                "context": "r1-A.draft",
                "independent": True,
            }
        )
        self.reject(
            {
                "op": "resolve",
                "id": "Q01",
                "file": "r1-A.draft.md",
                "context": "novelty-q1",
                "independent": True,
            }
        )
        self.commit(
            {
                "op": "resolve",
                "id": "Q01",
                "file": "q1.md",
                "context": "novelty-q1",
                "independent": True,
                "sources": ["S01@1"],
                **findings(),
            },
            {"op": "resume"},
        )
        # register(C) rejects missing context, draft author context, and reused step files.
        no_ctx = audit()
        del no_ctx["context"], no_ctx["independent"]
        self.reject(dict(self.claim(), novelty=no_ctx))
        self.reject(dict(self.claim(), novelty=dict(audit(), context="r1-A.draft")))
        self.reject(dict(self.claim(), novelty=dict(audit(), file="r1-A.draft.md")))
        self.reject(dict(self.claim(), novelty=dict(audit(), file="r1-A.proof.md")))
        self.commit(self.claim(), {"op": "write", "claims": ["C01@1"], "file": "cfp.md", "target": "模拟"})
        self.manuscript(1)
        # Referees cannot be claim draft author or lemma author.
        self.reject(
            {
                "op": "review",
                "id": "M01@1",
                "role": "correctness",
                "cleared": True,
                "report": report("r1-A.draft"),
            }
        )
        self.reject(
            {
                "op": "review",
                "id": "M01@1",
                "role": "correctness",
                "cleared": True,
                "report": report("first"),
            }
        )
        for role in REFEREES:
            self.commit(
                {
                    "op": "review",
                    "id": "M01@1",
                    "role": role,
                    "cleared": True,
                    "report": report(f"m1-{role}"),
                }
            )
        # Final auditor cannot be claim draft author.
        self.reject(
            {
                "op": "finish",
                "id": "M01@1",
                "checks": dict.fromkeys(FINAL, True),
                "report": report("r1-A.draft"),
            }
        )
        self.commit(
            {
                "op": "finish",
                "id": "M01@1",
                "checks": dict.fromkeys(FINAL, True),
                "report": report("m1-audit"),
            }
        )
        # Reopen -> new manuscript M01@2 cannot reuse M01@1's final audit report.
        self.commit(
            {"op": "reopen", "reason": "微调"},
            {"op": "write", "claims": ["C01@1"], "file": "cfp2.md", "target": "模拟"},
        )
        self.manuscript(2)
        self.reject(
            {
                "op": "review",
                "id": "M01@2",
                "role": "fit",
                "cleared": True,
                "report": {"context": "m2-fit", "file": "m1-audit.md", "independent": True},
            }
        )
        for role in REFEREES:
            self.commit(
                {
                    "op": "review",
                    "id": "M01@2",
                    "role": role,
                    "cleared": True,
                    "report": report(f"m2-{role}"),
                }
            )
        self.reject(
            {
                "op": "finish",
                "id": "M01@2",
                "checks": dict.fromkeys(FINAL, True),
                "report": {"context": "m2-audit", "file": "m1-audit.md", "independent": True},
            }
        )

    def test_legacy_replay_without_new_isolation_fields(self):
        # Craft a historical v1 journal: offer without audit/registered S, resolve without context,
        # register(C) without novelty.context, and cross with boolean pass.
        legacy_topic = topic()
        del legacy_topic["audit"]
        legacy_nov = audit()
        del legacy_nov["context"], legacy_nov["independent"]
        events_spec = [
            ({"op": "offer", "topics": [legacy_topic]}, ["topic.md"]),
            (
                {
                    "op": "select",
                    "topic": "T01@1",
                    "user": "选 T01",
                    "commitment": "目标",
                    "target": "会议",
                },
                [],
            ),
            ({"op": "issue", "id": "Q01", "detail": "旧疑点"}, []),
            ({"op": "begin", "routes": {"A": "C01@1"}}, []),
            (step("A.draft", 1), ["r1-A.draft.md"]),
            (step("A.proof", 1), ["r1-A.proof.md"]),
            (step("A.adversary", 1), ["r1-A.adversary.md"]),
            (step("cross", 1), ["r1-cross.md"]),
            ({"op": "resolve", "id": "Q01", "file": "old-q1.md"}, ["old-q1.md"]),
            ({"op": "close", "file": "old-close.md", "progress": True}, ["old-close.md"]),
            (
                {"op": "register", "id": "S01@1", "deps": [], "file": "source.md", "location": "定理 1"},
                ["source.md"],
            ),
            (
                {
                    "op": "register",
                    "id": "C01@1",
                    "deps": [],
                    "file": "r1-A.draft.md",
                    "round": "R001",
                    "route": "A",
                    "performance": False,
                    "novelty": legacy_nov,
                },
                ["r1-A.draft.md", "audit.md"],
            ),
        ]
        file = self.root / harness.JOURNAL
        log = json.loads(file.read_text(encoding="utf-8"))
        for idx, (action, paths) in enumerate(events_spec, 1):
            for p in paths:
                self.put(p)
            ev = {
                "rev": idx,
                "time": harness.stamp(),
                "action": action,
                "files": {p: harness.evidence(self.root, p) for p in sorted(set(paths))},
                "prev": log["tip"],
            }
            log["tip"] = harness.checksum(ev)
            log["events"].append(ev)
        file.write_text(harness.encode(log) + "\n", encoding="utf-8")
        self.rev = len(events_spec)
        harness.execute(self.base, self.name, "sync", at=self.rev)
        res = self.read("verify")
        self.assertTrue(res["ok"])
        self.assertEqual(res["rev"], len(events_spec))
        self.assertNotIn("legacy_coverage", res)

    def test_dead_end_nodes_and_lemma_provenance(self):
        self.register_source()
        # Method-failed D node can be registered during discover without verification.
        self.commit(
            {
                "op": "register",
                "id": "D01@1",
                "deps": ["S01@1"],
                "file": "dead-ends/D01-v1.md",
                "category": "method_failed",
                "summary": "直接归约在模数较小时失效",
                "reopen_if": "出现新降模引理",
                "modes": ["norm-bound-loose"],
            }
        )
        # Falsified D node requires author + independent verification.
        self.reject(
            {
                "op": "register",
                "id": "D02@1",
                "deps": [],
                "file": "dead-ends/D02-v1.md",
                "category": "falsified",
                "summary": "存在反例",
                "reopen_if": "改变前提",
            }
        )
        self.reject(
            {
                "op": "register",
                "id": "D02@1",
                "deps": [],
                "file": "dead-ends/D02-v1.md",
                "category": "falsified",
                "summary": "存在反例",
                "reopen_if": "改变前提",
                "author": "same-ctx",
                "verification": report("same-ctx"),
            }
        )
        self.commit(
            {
                "op": "register",
                "id": "D02@1",
                "deps": [],
                "file": "dead-ends/D02-v1.md",
                "category": "falsified",
                "summary": "存在最小维反例",
                "reopen_if": "加强前提假设",
                "author": "finder",
                "verification": report("checker"),
            }
        )
        self.commit({"op": "offer", "topics": [topic()]})
        self.commit(
            {
                "op": "select",
                "topic": "T01@1",
                "user": "选择 T01",
                "commitment": "紧致性",
                "target": "模拟",
            }
        )
        # Aborted round can still be cited as from_round when salvaging a verified lemma.
        self.commit(
            {"op": "begin", "routes": {"A": "C01@1"}},
            step("A.draft", 1),
            {"op": "abort", "file": "r1-abort.md", "reason": "主路线受阻"},
        )
        self.reject(
            {
                "op": "register",
                "id": "L01@1",
                "deps": ["S01@1"],
                "file": "proofs/L01-v1.md",
                "author": "a1",
                "from_route": "A",
                "verification": report("v1"),
            }
        )
        self.commit(
            {
                "op": "register",
                "id": "L01@1",
                "deps": ["S01@1"],
                "file": "proofs/L01-v1.md",
                "author": "a1",
                "from_round": "R001",
                "from_route": "A",
                "verification": report("v1"),
            }
        )
        # Close with structured failure_modes.
        self.commit(
            {"op": "begin", "routes": {"A": "C02@1"}},
            {"op": "step", "step": "A.draft", "context": "r2-A.draft", "file": "r2-A.draft.md", "status": "dead_end"},
            {"op": "close", "file": "r2-close.md", "progress": False, "failure_modes": ["adaptive-query"]},
        )
        self.assertEqual(self.read()["state"]["rounds"]["R002"]["failure_modes"], ["adaptive-query"])
        # Withdrawing S01@1 cascades to D01@1 and L01@1, leaving D02@1 intact.
        self.commit({"op": "withdraw", "id": "S01@1", "reason": "勘误"})
        nodes = self.read()["state"]["nodes"]
        self.assertIn("withdrawn", nodes["D01@1"])
        self.assertIn("withdrawn", nodes["L01@1"])
        self.assertNotIn("withdrawn", nodes["D02@1"])

    def test_pack_isolation_and_cli(self):
        self.select()
        self.sources()
        self.register_source("S02@1", "source-withdrawn.md")
        self.commit({"op": "withdraw", "id": "S02@1", "reason": "已撤回"})
        self.commit(
            {"op": "note", "text": "SECRET_COORDINATOR_NOTE"},
            {
                "op": "register",
                "id": "D01@1",
                "deps": ["S01@1"],
                "file": "dead-ends/D01-v1.md",
                "category": "method_failed",
                "summary": "旧路线失败",
                "reopen_if": "新引理",
                "modes": ["adaptive-query"],
            },
            {"op": "begin", "routes": {"A": "C01@1", "B": "C02@1"}},
            step("A.draft", 1),
            step("B.draft", 1),
            step("A.proof", 1),
        )
        # Researcher for A sees D01@1 and S01@1, never sibling draft B or withdrawn S02@1 or note.
        p_res = harness.pack(self.base, self.name, "researcher", route="A")
        self.assertTrue(p_res["ok"])
        self.assertNotIn("SECRET_COORDINATOR_NOTE", json.dumps(p_res))
        self.assertIn("dead-ends/D01-v1.md", p_res["allowed_files"])
        self.assertIn("source.md", p_res["allowed_files"])
        self.assertNotIn("r1-B.draft.md", p_res["allowed_files"])
        self.assertNotIn("source-withdrawn.md", p_res["allowed_files"])
        # Proof/adversary on A see A.draft only, never B.draft or A.proof, and exclude A.draft ctx.
        p_adv = harness.pack(self.base, self.name, "adversary", route="A")
        self.assertIn("r1-A.draft.md", p_adv["allowed_files"])
        self.assertNotIn("r1-B.draft.md", p_adv["allowed_files"])
        self.assertNotIn("r1-A.proof.md", p_adv["allowed_files"])
        self.assertIn("r1-A.draft", p_adv["excluded_contexts"])
        self.assertNotIn("SECRET_COORDINATOR_NOTE", json.dumps(p_adv))
        # Cross sees both candidate drafts but NOT A.proof.
        p_cross = harness.pack(self.base, self.name, "cross")
        self.assertIn("r1-A.draft.md", p_cross["allowed_files"])
        self.assertIn("r1-B.draft.md", p_cross["allowed_files"])
        self.assertNotIn("r1-A.proof.md", p_cross["allowed_files"])
        # Novelty on C01@1 sees A.draft + active S01@1, excludes draft author.
        p_nov = harness.pack(self.base, self.name, "novelty", target="C01@1")
        self.assertIn("r1-A.draft.md", p_nov["allowed_files"])
        self.assertIn("source.md", p_nov["allowed_files"])
        self.assertNotIn("source-withdrawn.md", p_nov["allowed_files"])
        self.assertEqual(p_nov["excluded_contexts"], ["r1-A.draft"])
        # Complete round, register C01@1, move to manuscript review, and test referee/auditor packs.
        self.commit(
            step("A.adversary", 1),
            step("B.proof", 1),
            step("B.adversary", 1),
            step("cross", 1),
            {"op": "close", "file": "r1-close.md", "progress": True, "failure_modes": ["norm-gap"]},
            self.claim(),
            {"op": "write", "claims": ["C01@1"], "file": "cfp.md", "target": "模拟"},
        )
        self.manuscript(1)
        self.commit(
            {
                "op": "review",
                "id": "M01@1",
                "role": "correctness",
                "cleared": True,
                "report": report("ref-corr"),
            }
        )
        p_ref = harness.pack(self.base, self.name, "referee", referee_role="novelty")
        self.assertIn("v1.pdf", p_ref["allowed_files"])
        self.assertNotIn("ref-corr.md", p_ref["allowed_files"])
        self.assertNotIn("SECRET_COORDINATOR_NOTE", json.dumps(p_ref))
        for ctx in ("writer", "r1-A.draft", "first", "ref-corr"):
            self.assertIn(ctx, p_ref["excluded_contexts"])
        p_aud = harness.pack(self.base, self.name, "auditor")
        self.assertIn("ref-corr.md", p_aud["allowed_files"])
        self.assertIn("dead-ends/D01-v1.md", p_aud["allowed_files"])
        self.assertNotIn("SECRET_COORDINATOR_NOTE", json.dumps(p_aud))
        p_adv_role = harness.pack(self.base, self.name, "advisor")
        self.assertEqual(p_adv_role["context"]["recent_rounds"][0]["failure_modes"], ["norm-gap"])
        self.assertNotIn("SECRET_COORDINATOR_NOTE", json.dumps(p_adv_role))
        # Isolated lemma pack validates candidate file.
        self.put("proofs/candidate.md")
        p_lem = harness.pack(self.base, self.name, "lemma", target="proofs/candidate.md")
        self.assertIn("proofs/candidate.md", p_lem["allowed_files"])
        self.assertNotIn("source.md", p_lem["allowed_files"])
        # CLI pack returns 0 when valid and 1 when STATE.md is corrupted.
        cli = subprocess.run(
            [
                sys.executable,
                "-B",
                str(ROOT / "tools/harness.py"),
                "--root",
                str(self.base),
                "pack",
                self.name,
                "--role",
                "auditor",
            ],
            check=False,
            text=True,
            capture_output=True,
        )
        self.assertEqual(cli.returncode, 0, cli.stderr)
        self.assertTrue(json.loads(cli.stdout)["ok"])
        (self.root / harness.VIEW).write_text("tampered", encoding="utf-8")
        cli_bad = subprocess.run(
            [
                sys.executable,
                "-B",
                str(ROOT / "tools/harness.py"),
                "--root",
                str(self.base),
                "pack",
                self.name,
                "--role",
                "auditor",
            ],
            check=False,
            text=True,
            capture_output=True,
        )
        self.assertEqual(cli_bad.returncode, 1)
        self.assertFalse(json.loads(cli_bad.stdout)["ok"])

    def test_audit_manuscript_static_checks_and_cli(self):
        self.writing()
        # Create clean anonymous manuscript with valid bib, labels, log, and claims_map.
        (self.root / "paper" / "v1").mkdir(parents=True, exist_ok=True)
        (self.root / "paper" / "v1" / "refs.bib").write_text(
            "@inproceedings{reg05, title={LWE}, author={Regev}, year={2005}}\n",
            encoding="utf-8",
        )
        (self.root / "paper" / "v1" / "main.tex").write_text(
            "\\documentclass{article}\n"
            "\\author{Anonymous}\n"
            "\\begin{document}\n"
            "\\section{Introduction}\\label{sec:intro}\n"
            "See Section~\\ref{sec:intro} and \\cite{reg05}.\n"
            "\\begin{theorem}\\label{thm:main}Result.\\end{theorem}\n"
            "\\bibliography{refs}\n"
            "\\end{document}\n",
            encoding="utf-8",
        )
        (self.root / "paper" / "v1" / "main.pdf").write_bytes(b"%PDF-1.4\n/Author ()\n")
        (self.root / "paper" / "v1" / "main.log").write_text("Output written on main.pdf.\n", encoding="utf-8")
        (self.root / "paper" / "v1" / "claims.json").write_text(
            json.dumps([{"node": "C01@1", "label": "thm:main"}]), encoding="utf-8"
        )
        self.commit(
            {
                "op": "manuscript",
                "id": "M01@1",
                "author": "writer",
                "pdf": "paper/v1/main.pdf",
                "source": "paper/v1/main.tex",
            }
        )
        clean = harness.audit_manuscript(
            self.base,
            self.name,
            claims_map_path="paper/v1/claims.json",
            forbidden_terms=["SecretLab"],
        )
        self.assertTrue(clean["ok"], clean)
        self.assertEqual(clean["summary"]["citations"], 1)
        self.assertEqual(clean["summary"]["labels"], 2)

        # Now revise to M01@2 with intentional leaks, missing cite/ref, TODO, PDF Author, and log error.
        self.commit({"op": "revise", "reason": "测试静态审计拦截"})
        (self.root / "paper" / "v2").mkdir(parents=True, exist_ok=True)
        (self.root / "paper" / "v2" / "refs.bib").write_text(
            "@inproceedings{reg05, title={LWE}}\n", encoding="utf-8"
        )
        (self.root / "paper" / "v2" / "main.tex").write_text(
            "\\author{Alice Smith}\n"
            "\\thanks{Supported by SecretLab}\n"
            "TODO fix proof \\cite{missing99} \\ref{thm:ghost}\n"
            "Path /Users/alice/paper and https://github.com/alice/repo\n"
            "\\bibliography{refs}\n",
            encoding="utf-8",
        )
        (self.root / "paper" / "v2" / "main.pdf").write_bytes(b"%PDF-1.4\n/Author (Alice Smith)\n")
        (self.root / "paper" / "v2" / "main.log").write_text(
            "! LaTeX Error: File missing.\nOverfull \\hbox (12pt too wide)\n", encoding="utf-8"
        )
        (self.root / "paper" / "v2" / "claims.json").write_text(
            json.dumps([{"node": "C01@1", "label": "thm:missing"}]), encoding="utf-8"
        )
        self.reject(dict(op="preflight", id="M01@2", author="writer", editor="editor",
                         visual=report("visual"), source="paper/v2/main.tex", pdf="paper/v2/main.pdf",
                         log="paper/v2/main.log", mapping="paper/v2/claims.json"))
        cli = subprocess.run(
            [
                sys.executable,
                "-B",
                str(ROOT / "tools/harness.py"),
                "--root",
                str(self.base),
                "preflight-manuscript",
                self.name,
                "--source", "paper/v2/main.tex", "--pdf", "paper/v2/main.pdf",
                "--log", "paper/v2/main.log", "--mapping",
                "paper/v2/claims.json",
                "--forbidden-term",
                "SecretLab",
            ],
            check=False,
            text=True,
            capture_output=True,
        )
        self.assertEqual(cli.returncode, 1)
        dirty = json.loads(cli.stdout)
        self.assertFalse(dirty["ok"])
        joined = "\n".join(dirty["issues"])
        for needle in (
            "TODO",
            "missing99",
            "thm:ghost",
            "Alice Smith",
            "\\thanks",
            "本机绝对路径",
            "代码仓库链接",
            "SecretLab",
            "PDF 元数据 /Author",
            "LaTeX Error",
            "thm:missing",
        ):
            self.assertIn(needle, joined)
        self.assertTrue(any("Overfull" in w for w in dirty["warnings"]))

    def test_scope_event_pack_routing_and_cli_crypto(self):
        # Legacy project without scope keeps STATE.md valid and scope=None.
        initial_state = self.read("verify")
        self.assertTrue(initial_state["ok"])
        self.assertIsNone(initial_state["scope"])

        # Register broad + fine-grained scope in discover phase.
        self.commit(
            {
                "op": "scope",
                "domain": "零知识证明与可验证计算",
                "focus": "折叠方案的多实例递归验证开销",
                "profiles": ["zk"],
                "constraints": "聚焦理论归约与可靠性分析，排除纯 GPU 工程加速",
                "checklists": ["检查 Schwartz-Zippel 域大小", "核对多轮 Fiat-Shamir 轮间可靠性"],
                "user": "研究折叠方案的多实例递归验证开销",
            }
        )
        st = self.read("status")
        self.assertTrue(st["ok"])
        self.assertEqual(st["scope"]["domain"], "零知识证明与可验证计算")
        self.assertEqual(st["scope"]["focus"], "折叠方案的多实例递归验证开销")
        self.assertEqual(st["scope"]["profiles"], ["zk"])
        state_md = (self.root / "STATE.md").read_text(encoding="utf-8")
        self.assertIn("零知识证明与可验证计算 / 折叠方案的多实例递归验证开销", state_md)
        self.assertIn("核对多轮 Fiat-Shamir 轮间可靠性", state_md)

        # Scout pack exposes scope, guides (without lattice doc), and active sources/dead-ends, hiding note.
        self.put("source.md")
        self.commit(
            {"op": "note", "text": "SECRET_SCOPE_NOTE"},
            {"op": "register", "id": "S01@1", "file": "source.md", "deps": [], "location": "ePrint 2025/001"},
        )
        p_scout = harness.pack(self.base, self.name, "scout")
        self.assertTrue(p_scout["ok"])
        self.assertEqual(p_scout["scope"]["profiles"], ["zk"])
        self.assertIn("docs/domain-profiles.md", p_scout["domain_guides"])
        self.assertNotIn("docs/lattice-cryptography.md", p_scout["domain_guides"])
        self.assertNotIn("SECRET_SCOPE_NOTE", json.dumps(p_scout))
        self.assertIn("source.md", p_scout["allowed_files"])

        # Offer a topic, then refine scope in choose phase -> clears old topics and returns to discover.
        self.commit({"op": "offer", "topics": [topic("T01@1")]})
        self.assertEqual(self.read("verify")["phase"], "待选择")
        self.commit(
            {
                "op": "scope",
                "domain": "后量子零知识证明",
                "focus": "基于格的折叠方案递归开销",
                "profiles": ["zk", "lattice"],
                "checklists": ["核对折叠范数增长", "核对挑战集可逆性"],
                "user": "改为基于格的折叠方案",
            }
        )
        after_narrow = self.read("status")
        self.assertEqual(after_narrow["phase"], "发现")
        self.assertEqual(after_narrow["state"]["topics"], [])

        # Re-offer with new version, select, begin round, and confirm pack routes lattice + zk guides/tools.
        self.commit(
            {"op": "offer", "topics": [topic("T02@1")]},
            {"op": "select", "topic": "T02@1", "user": "选 T02@1", "commitment": "格折叠范数界", "target": "CRYPTO"},
        )
        # Updating scope during research is rejected until reselect.
        self.reject({"op": "scope", "domain": "对称密码", "user": "中途切换"})
        self.commit({"op": "begin", "routes": {"A": "C01@1"}})
        self.put("r1-a.md")
        self.commit({"op": "step", "step": "A.draft", "file": "r1-a.md", "context": "auth-a"})
        p_proof = harness.pack(self.base, self.name, "proof", route="A")
        self.assertTrue(p_proof["ok"])
        self.assertIn("docs/cryptography-verification.md", p_proof["domain_guides"])
        self.assertIn("docs/lattice-cryptography.md", p_proof["domain_guides"])
        self.assertIn("lattice", p_proof["recommended_tools"])
        self.assertIn("crypto", p_proof["recommended_tools"])
        self.assertEqual(p_proof["scope"]["checklists"], ["核对折叠范数增长", "核对挑战集可逆性"])

        # After aborting round and reselect, scope can be changed again for a new direction.
        self.put("r1-abort.md")
        self.commit(
            {"op": "abort", "file": "r1-abort.md", "reason": "改换方向"},
            {"op": "reselect", "reason": "转向对称密码分析"},
            {
                "op": "scope",
                "domain": "对称密码分析",
                "focus": "Poseidon2 代数分析",
                "profiles": ["symmetric", "zk"],
                "user": "转向 Poseidon2 代数分析",
            },
        )
        self.assertEqual(self.read("verify")["scope"]["domain"], "对称密码分析")

        # CLI smoke test for crypto subcommand and pack --role scout.
        cli_crypto = subprocess.run(
            [sys.executable, "-B", str(ROOT / "tools/harness.py"), "crypto"],
            input=json.dumps({"mode": "birthday", "domain_bits": 256, "queries": "2^64", "target_bits": 128}),
            check=False,
            text=True,
            capture_output=True,
        )
        self.assertEqual(cli_crypto.returncode, 0, cli_crypto.stderr)
        self.assertTrue(json.loads(cli_crypto.stdout)["ok"])
        cli_scout = subprocess.run(
            [
                sys.executable,
                "-B",
                str(ROOT / "tools/harness.py"),
                "--root",
                str(self.base),
                "pack",
                self.name,
                "--role",
                "scout",
            ],
            check=False,
            text=True,
            capture_output=True,
        )
        self.assertEqual(cli_scout.returncode, 0, cli_scout.stderr)
        scout_json = json.loads(cli_scout.stdout)
        self.assertEqual(scout_json["scope"]["focus"], "Poseidon2 代数分析")

    def test_autonomous_mode_cogentic_roles_subgoals_directives_and_plan(self):
        # 1. Discover & Offer -> plan requires human topic selection.
        self.put("src.md")
        self.put("topic.md")
        self.put("topic-audit-T01@1.md")
        self.commit(
            {
                "op": "scope",
                "domain": "格密码",
                "focus": "QROM 下紧致 KEM 归约",
                "profiles": ["lattice", "foundations"],
                "checklists": ["核对 O2H 平方根损失", "核对 λ=128 非平凡性"],
                "user": "研究 QROM 下格基 KEM 的紧致归约",
            },
            {"op": "register", "id": "S01@1", "file": "src.md", "deps": [], "location": "v2 定理 3"},
            {"op": "offer", "topics": [topic("T01@1")]},
        )
        p_choose = harness.plan(self.base, self.name)
        self.assertTrue(p_choose["ok"])
        self.assertTrue(p_choose["human_input_required"])
        self.assertFalse(p_choose["autonomous_continue"])
        self.assertEqual(p_choose["stage"], "await_topic_selection")

        # 2. User selects topic in autonomous mode -> defaults: 12 rounds, 4 routes, 5 revisions.
        self.commit(
            {
                "op": "select",
                "topic": "T01@1",
                "user": "选定 T01@1，其余全自动跑完",
                "commitment": "给出 QROM 下无平方根退化的具体紧致界",
                "core_goals": {"G01":"单查询重编程引理","G02":"多查询 Rényi 合成"},
                "target": "CRYPTO",
                "mode": "autonomous",
            }
        )
        st = self.read()
        self.assertEqual(st["mode"], "autonomous")
        self.assertEqual(st["max_rounds"], 12)
        self.assertEqual(st["max_routes"], 4)
        self.assertEqual(st["max_revisions"], 5)
        self.assertEqual(st["remaining"], 12)

        self.assertEqual(harness.plan(self.base, self.name)["suggested_routes"], ["A"])
        simulated = st["state"]
        simulated["stalled"] = 5
        widened = harness.build_plan(simulated)
        self.assertEqual(widened["suggested_routes"], list("ABCD"))
        self.assertEqual(widened["tasks"][0]["role"], "advisor")

        # 3. Subgoal DAG creation & validation (verified requires L/C/X evidence).
        self.commit(
            {"op": "subgoal", "id": "G01", "title": "单查询重编程引理", "status": "open"},
            {"op": "subgoal", "id": "G02", "title": "多查询 Rényi 合成", "status": "open", "parent": "G01"},
        )
        self.reject({"op": "subgoal", "id": "G01", "title": "循环", "status": "open", "parent": "G02"})
        self.reject({"op": "subgoal", "id": "G01", "title": "无证据通过", "status": "verified"})

        # 4. Summarizer pack & 4-route parallel begin with sealed per-route briefs.
        p_sum = harness.pack(self.base, self.name, "summarizer", route="A")
        self.assertTrue(p_sum["ok"])
        self.assertEqual(p_sum["prompt"], "prompts/research/summarizer.md")
        self.assertEqual(len(p_sum["context"]["subgoals"]), 2)

        for rt in ("A", "B", "C", "D"):
            self.put(f"rounds/R001/brief-{rt}.md")
        # Duplicate brief file across routes rejected.
        self.reject(
            {
                "op": "begin",
                "routes": {"A": "C01@1", "B": "C02@1"},
                "briefs": {"A": "rounds/R001/brief-A.md", "B": "rounds/R001/brief-A.md"},
            }
        )
        self.commit(
            {
                "op": "begin",
                "routes": {"A": "C01@1", "B": "C02@1", "C": "C03@1", "D": "C04@1"},
                "briefs": {
                    "A": "rounds/R001/brief-A.md",
                    "B": "rounds/R001/brief-B.md",
                    "C": "rounds/R001/brief-C.md",
                    "D": "rounds/R001/brief-D.md",
                },
            }
        )
        # Researcher A receives brief-A.md only (never sibling briefs).
        p_res_a = harness.pack(self.base, self.name, "researcher", route="A")
        self.assertTrue(p_res_a["ok"])
        self.assertEqual(p_res_a["context"]["brief_file"], "rounds/R001/brief-A.md")
        self.assertIn("rounds/R001/brief-A.md", p_res_a["allowed_files"])
        self.assertNotIn("rounds/R001/brief-B.md", p_res_a["allowed_files"])

        # Plan shows 4 parallelizable researcher draft tasks.
        pl_draft = harness.plan(self.base, self.name)
        self.assertTrue(pl_draft["autonomous_continue"])
        self.assertTrue(pl_draft["parallelizable"])
        self.assertEqual(pl_draft["stage"], "round_draft")
        self.assertEqual(len(pl_draft["tasks"]), 4)

        # Submit drafts: A/B candidates, C/D dead_end.
        for rt in ("A", "B", "C", "D"):
            self.put(f"r1-{rt}.draft.md")
        self.commit(
            {"op": "step", "step": "A.draft", "file": "r1-A.draft.md", "context": "r1-a"},
            {"op": "step", "step": "B.draft", "file": "r1-B.draft.md", "context": "r1-b"},
            {"op": "step", "step": "C.draft", "file": "r1-C.draft.md", "context": "r1-c", "status": "dead_end"},
            {"op": "step", "step": "D.draft", "file": "r1-D.draft.md", "context": "r1-d", "status": "dead_end"},
        )
        pl_verify = harness.plan(self.base, self.name)
        self.assertEqual(pl_verify["stage"], "round_verify")
        self.assertTrue(pl_verify["parallelizable"])
        self.assertEqual(len(pl_verify["tasks"]), 4)  # A.proof, A.adversary, B.proof, B.adversary

        # Experimenter pack works on active route A and recommends formal + lattice + bound.
        p_exp = harness.pack(self.base, self.name, "experimenter", route="A")
        self.assertTrue(p_exp["ok"])
        self.assertIn("formal", p_exp["recommended_tools"])
        self.assertIn("lattice", p_exp["recommended_tools"])

        # Complete verification & cross (A passes, B fails), then check round_settle plan & ledger pack.
        for lbl in ("A.proof", "A.adversary", "B.proof", "B.adversary", "cross"):
            self.put(f"r1-{lbl}.md")
        self.commit(
            {"op": "step", "step": "A.proof", "file": "r1-A.proof.md", "context": "p-a", "independent": True, "pass": True},
            {"op": "step", "step": "A.adversary", "file": "r1-A.adversary.md", "context": "adv-a", "independent": True, "pass": True},
            {"op": "step", "step": "B.proof", "file": "r1-B.proof.md", "context": "p-b", "independent": True, "pass": False},
            {"op": "step", "step": "B.adversary", "file": "r1-B.adversary.md", "context": "adv-b", "independent": True, "pass": True},
            {"op": "step", "step": "cross", "file": "r1-cross.md", "context": "cr-1", "independent": True, "verdicts": {"A": True, "B": False}},
        )
        pl_settle = harness.plan(self.base, self.name)
        self.assertEqual(pl_settle["stage"], "round_settle")
        self.assertIn("ledger", [t["role"] for t in pl_settle["tasks"]])
        self.assertIn("novelty", [t["role"] for t in pl_settle["tasks"]])
        self.assertIn("advisor", [t["role"] for t in pl_settle["tasks"]])
        diagnosis = harness.pack(self.base, self.name, "advisor")
        self.assertIn("r1-B.proof.md", diagnosis["allowed_files"])
        self.assertIn("p-b", diagnosis["excluded_contexts"])
        self.assertFalse(diagnosis["context"]["recent_rounds"][-1]["steps"]["B.proof"])
        p_ledger = harness.pack(self.base, self.name, "ledger")
        self.assertTrue(p_ledger["ok"])
        self.assertIn("r1-A.draft.md", p_ledger["allowed_files"])

        # 5. Close round with persistent prover/verifier directives, then adapt more directives.
        self.put("r1-rec.md")
        self.put("advisor-1.md")
        self.commit(
            {
                "op": "close",
                "file": "r1-rec.md",
                "progress": True,
                "failure_modes": ["missing-o2h-sqrt"],
                "prover_directives": ["给出 λ=128 具体代入检验"],
                "verifier_directives": ["强制使用 crypto game_hop 复算"],
            },
            {
                "op": "adapt",
                "prover": ["列出预言机状态转移表"],
                "verifier": ["构造重复与乱序查询反例"],
                "file": "advisor-1.md",
            },
        )
        p_adv = harness.pack(self.base, self.name, "advisor")
        self.assertEqual(len(p_adv["context"]["directives"]["prover"]), 2)
        self.assertEqual(len(p_adv["context"]["directives"]["verifier"]), 2)

        # 6. Autonomous mode runs 4 rounds continuously without requiring new-batch.
        for rid in (2, 3, 4):
            self.put(f"r{rid}-a.md")
            self.put(f"r{rid}-rec.md")
            self.commit(
                {"op": "begin", "routes": {"A": f"C{rid + 10}@1"}},
                {"op": "step", "step": "A.draft", "file": f"r{rid}-a.md", "context": f"auth-{rid}", "status": "dead_end"},
                {"op": "close", "file": f"r{rid}-rec.md", "progress": True},
            )
        self.assertEqual(self.read()["used"], 4)
        self.assertEqual(self.read()["remaining"], 8)

        # 7. Register L01@1, verify G01 -> withdraw S01@1 automatically reopens G01!
        self.put("proofs/L01.md")
        self.put("reviews/L01.md")
        self.commit(
            {
                "op": "register",
                "id": "L01@1",
                "file": "proofs/L01.md",
                "deps": ["S01@1"],
                "author": "r1-a",
                "from_round": "R001",
                "from_route": "A",
                "verification": {"file": "reviews/L01.md", "context": "iso-l1", "independent": True},
            },
            {"op": "subgoal", "id": "G01", "title": "单查询重编程引理", "status": "verified", "evidence": "L01@1"},
        )
        self.assertEqual(self.read()["state"]["subgoals"]["G01"]["status"], "verified")
        # Register S02@1 + L02@1 + C01@1 so we can also test withdraw auto-reopen on G01 cleanly.
        self.commit({"op": "withdraw", "id": "S01@1", "reason": "勘误新增假设"})
        self.assertEqual(self.read()["state"]["subgoals"]["G01"]["status"], "open")
        self.assertEqual(self.read()["state"]["subgoals"]["G01"]["reopened_by"]["source"], "S01@1")

        # Re-verify with fresh S02@1 -> L01@2 -> C01@1 -> close G01 & G02 -> ready_to_write!
        self.put("sources/S02.md")
        self.put("proofs/L01-v2.md")
        self.put("reviews/L01-v2.md")
        self.put("novelty/C01.md")
        self.commit(
            {"op": "register", "id": "S02@1", "file": "sources/S02.md", "deps": [], "location": "ePrint v2"},
            {
                "op": "register",
                "id": "L01@2",
                "file": "proofs/L01-v2.md",
                "deps": ["S02@1"],
                "author": "r1-a",
                "verification": {"file": "reviews/L01-v2.md", "context": "iso-l2", "independent": True},
            },
            {
                "op": "register",
                "id": "C01@1",
                "file": "r1-A.draft.md",
                "deps": ["L01@2"],
                "round": "R001",
                "route": "A",
                "performance": False,
                "novelty": {
                    **findings(),
                    "paths": [
                        {
                            "kind": "transform",
                            "source": "S02@1",
                            "locator": "v2 定理 3",
                            "mapping": "原定理要求更强假设",
                            "result": "blocked",
                            "gap": "未覆盖非零错误",
                        }
                    ],
                    "claim": "C01@1",
                    "decision": "clear",
                    "file": "novelty/C01.md",
                    "context": "nov-c1",
                    "independent": True,
                    "sources": ["S02@1"],
                    "layers": {k: "检查 " + k for k in LAYERS},
                },
            },
            {"op": "subgoal", "id": "G01", "title": "单查询重编程引理", "status": "verified", "evidence": "L01@2"},
            {"op": "subgoal", "id": "G02", "title": "多查询 Rényi 合成", "status": "verified", "parent": "G01", "evidence": "C01@1"},
        )
        self.assertEqual(harness.plan(self.base,self.name)["stage"], "significance")
        self.commit(dict(op="significance",target="C01@1",report=report("value-C01"),confidence="high"))
        pl_write = harness.plan(self.base, self.name)
        self.assertEqual(pl_write["stage"], "venue_selection")
        self.assertTrue(pl_write["autonomous_continue"])
        p_venue = harness.pack(self.base, self.name, "venue")
        self.assertTrue(p_venue["ok"])
        self.assertEqual(p_venue["context"]["claims"], ["C01@1"])

        # 8. Write -> writer pack -> 3 autonomous revision cycles (exceeding supervised limit 2!) -> finish!
        self.put("venue/v1.md")
        self.commit({"op": "write", "claims": ["C01@1"], "target": "CRYPTO 2027", "file": "venue/v1.md"})
        p_writer = harness.pack(self.base, self.name, "writer")
        self.assertTrue(p_writer["ok"])
        self.assertEqual(p_writer["context"]["max_revisions"], 5)

        for rev_i in (1, 2, 3):
            self.put(f"paper/v{rev_i}/main.pdf")
            tex_p = self.root / f"paper/v{rev_i}/main.tex"
            tex_p.parent.mkdir(parents=True, exist_ok=True)
            tex_p.write_text(
                "\\documentclass{article}\n\\author{Anonymous}\n\\begin{document}\n\\section{Introduction}\\label{thm:main}\n\\end{document}\n",
                encoding="utf-8",
            )
            self.commit(
                {
                    "op": "manuscript",
                    "id": f"M01@{rev_i}",
                    "author": f"writer-{rev_i}",
                    "pdf": f"paper/v{rev_i}/main.pdf",
                    "source": f"paper/v{rev_i}/main.tex",
                }
            )
            pl_rev = harness.plan(self.base, self.name)
            self.assertEqual(pl_rev["stage"], "blind_review")
            self.assertTrue(pl_rev["parallelizable"])
            self.assertEqual(len(pl_rev["tasks"]), 4)
            for idx, rrole in enumerate(REFEREES, 1):
                rfile = f"reviews/v{rev_i}/{rrole}.md"
                self.put(rfile)
                self.commit(
                    {
                        "op": "review",
                        "id": f"M01@{rev_i}",
                        "role": rrole,
                        "cleared": (rev_i == 3) or (rrole != "fit"),
                        "report": {"file": rfile, "context": f"ref-{rev_i}-{idx}", "independent": True},
                    }
                )
            if rev_i < 3:
                pl_tri = harness.plan(self.base, self.name)
                self.assertEqual(pl_tri["stage"], "triage_review")
                self.assertTrue(pl_tri["autonomous_continue"])
                self.commit({"op": "revise", "reason": f"第 {rev_i} 次自动返修排版"})
                # Writer pack on revision automatically includes prior referee reports.
                p_writer_rev = harness.pack(self.base, self.name, "writer")
                self.assertTrue(p_writer_rev["context"]["prior_reviews"])
                self.assertEqual(p_writer_rev["context"]["revision_base"]["id"], f"M01@{rev_i}")
                self.assertIn(f"paper/v{rev_i}/main.tex", p_writer_rev["allowed_files"])

        # Final audit stage & CLI plan + formal smoke checks.
        pl_final = harness.plan(self.base, self.name)
        self.assertEqual(pl_final["stage"], "final_audit")
        self.assertTrue(pl_final["autonomous_continue"])

        lean_p = self.root / "proofs/formal.lean"
        lean_p.parent.mkdir(parents=True, exist_ok=True)
        lean_p.write_text("theorem ok : 1 = 1 := rfl\n", encoding="utf-8")
        cli_formal = subprocess.run(
            [
                sys.executable,
                "-B",
                str(ROOT / "tools/harness.py"),
                "--root",
                str(self.base),
                "formal",
                "--project",
                self.name,
                "--file",
                "proofs/formal.lean",
            ],
            check=False,
            text=True,
            capture_output=True,
        )
        self.assertEqual(cli_formal.returncode, 0, cli_formal.stderr)
        self.assertTrue(json.loads(cli_formal.stdout)["ok"])

        cli_plan = subprocess.run(
            [sys.executable, "-B", str(ROOT / "tools/harness.py"), "--root", str(self.base), "plan", self.name],
            check=False,
            text=True,
            capture_output=True,
        )
        self.assertEqual(cli_plan.returncode, 0, cli_plan.stderr)
        self.assertEqual(json.loads(cli_plan.stdout)["stage"], "final_audit")

        self.put("reviews/v3/final.md")
        self.commit(
            {
                "op": "finish",
                "id": "M01@3",
                "checks": {k: True for k in FINAL},
                "report": {"file": "reviews/v3/final.md", "context": "final-auditor", "independent": True},
            }
        )
        pl_ready = harness.plan(self.base, self.name)
        self.assertEqual(pl_ready["stage"], "ready_for_human")
        self.assertFalse(pl_ready["autonomous_continue"])
        self.assertTrue(pl_ready["human_input_required"])
        # Confirm STATE.md renders mode, subgoals, and directives cleanly.
        state_md = (self.root / "STATE.md").read_text(encoding="utf-8")
        self.assertIn("全自动", state_md)
        self.assertIn("证明子目标树", state_md)
        self.assertIn("Process Advisor", state_md)


if __name__ == "__main__":
    unittest.main()
