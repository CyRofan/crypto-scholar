"""End-to-end tests for contract 5 fail-fast verification, context pruning, crypto contracts, incremental revise, and contract 4 replay."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import harness  # noqa: E402
import publication  # noqa: E402
import storage  # noqa: E402


def _write(root: Path, rel: str, content: str):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _write_pdf(root: Path, rel: str, text: str = "dummy"):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"%PDF-1.4\n1 0 obj <<>> endobj\n" + text.encode())


def _fake_pdfinfo_run(cmd, *args, **kwargs):
    if cmd and cmd[0] == "pdfinfo":
        return subprocess.CompletedProcess(cmd, 0, stdout=b"Pages: 6\nAuthor: \n", stderr=b"")
    raise AssertionError(f"Unexpected subprocess call: {cmd}")


class TestWorkflowAndHarness(unittest.TestCase):
    def _bootstrap_research(self, base: Path, name: str = "demo"):
        res = harness.make(base, name)
        self.assertTrue(res["ok"])
        root = base / name
        _write(root, "sources/s1.md", "Baseline paper S01\n")
        _write(root, "topics/t1.md", "Topic T01\n")
        _write(root, "topics/t1-val.md", "Significance report\n")
        _write(root, "novelty/t1.md", "Novelty report\n")

        rev = 0
        out = harness.execute(
            base,
            name,
            "apply",
            at=rev,
            actions=[
                {
                    "op": "scope",
                    "domain": "后量子公钥密码",
                    "focus": "非零解密错误 KEM 紧致归约",
                    "profiles": ["lattice", "public-key"],
                    "checklists": ["核对 QROM O2H 平方根项"],
                    "user": "研究 KEM 紧致归约",
                },
                {
                    "op": "register",
                    "id": "S01@1",
                    "deps": [],
                    "file": "sources/s1.md",
                    "location": "ePrint 2025/001 Thm 3",
                    "summary": "FO transform with perfect correctness",
                },
                {
                    "op": "topic_draft",
                    "id": "T01@1",
                    "title": "非零错误紧致归约",
                    "file": "topics/t1.md",
                    "author": "scout-1",
                    "perspective": "theory",
                },
                {
                    "op": "significance",
                    "target": "T01@1",
                    "confidence": "high",
                    "report": {"file": "topics/t1-val.md", "context": "sig-1", "independent": True},
                },
                {
                    "op": "offer",
                    "topics": [
                        {
                            "id": "T01@1",
                            "title": "非零错误紧致归约",
                            "scores": [5, 4, 4, 4, 4, 4],
                            "novelty": "clear",
                            "risk": False,
                            "test": "代入 λ=128",
                            "stop": "完全覆盖",
                            "file": "topics/t1.md",
                            "audit": {"file": "novelty/t1.md", "context": "nov-0", "independent": True},
                            "scope": "已查近两年 ePrint 与一般转换",
                            "paths": [
                                {
                                    "kind": "transform",
                                    "source": "S01@1",
                                    "locator": "Thm 3",
                                    "mapping": "需完美正确性",
                                    "result": "blocked",
                                    "gap": "不支持非零解密错误",
                                }
                            ],
                        }
                    ],
                },
                {
                    "op": "select",
                    "topic": "T01@1",
                    "user": "选第1个",
                    "commitment": "给出非零错误下的紧致归约",
                    "core_goals": {"G01": "证明核心重编程引理"},
                    "target": "PKC",
                    "mode": "autonomous",
                },
                {"op": "subgoal", "id": "G01", "title": "证明核心重编程引理", "status": "open"},
            ],
            with_plan=True,
        )
        self.assertTrue(out["ok"])
        return root, out

    def test_fail_fast_skips_adversary_and_cross_and_directives_cap(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root, plan = self._bootstrap_research(base)
            # Light cold start -> summarizer skipped!
            self.assertEqual(plan["stage"], "plan_next_round")
            self.assertEqual(plan["tasks"][0]["role"], "coordinator")
            rev = plan["rev"]

            # Begin round R001 with routes A and B.
            _write(root, "rounds/R001/A.md", "Draft A\n")
            _write(root, "rounds/R001/B.md", "Draft B\n")
            _write(root, "rounds/R001/A-proof.md", "Proof A fatal\n")
            _write(root, "rounds/R001/B-proof.md", "Proof B fatal\n")
            _write(root, "rounds/R001/record.md", "Round 1 failed\n")

            plan = harness.execute(
                base,
                "demo",
                "apply",
                at=rev,
                actions=[
                    {"op": "begin", "routes": {"A": "C01@1", "B": "C02@1"}},
                    {"op": "step", "step": "A.draft", "file": "rounds/R001/A.md", "context": "auth-a", "deps": ["S01@1"]},
                    {"op": "step", "step": "B.draft", "file": "rounds/R001/B.md", "context": "auth-b", "deps": ["S01@1"]},
                ],
                with_plan=True,
            )
            # Fail-fast stage 1: only proof tasks dispatched first (not adversary yet!).
            self.assertEqual(plan["stage"], "round_verify")
            self.assertEqual({t["role"] for t in plan["tasks"]}, {"proof"})
            self.assertTrue(all(t["model_tier"] == "deep" for t in plan["tasks"]))

            # Both routes fail fatally -> adversary AND cross are both skipped automatically!
            plan = harness.execute(
                base,
                "demo",
                "apply",
                at=plan["rev"],
                actions=[
                    {
                        "op": "step",
                        "step": "A.proof",
                        "file": "rounds/R001/A-proof.md",
                        "context": "prf-a",
                        "independent": True,
                        "pass": False,
                        "fatal": True,
                    },
                    {
                        "op": "step",
                        "step": "B.proof",
                        "file": "rounds/R001/B-proof.md",
                        "context": "prf-b",
                        "independent": True,
                        "pass": False,
                        "fatal": True,
                    },
                ],
                with_plan=True,
            )
            self.assertEqual(plan["stage"], "round_settle")
            self.assertEqual([t["role"] for t in plan["tasks"]], ["ledger", "advisor"])

            # Close with > MAX_DIRECTIVES prover directives -> capped cleanly at 8, failure_ledger updated.
            many_dirs = [f"directive-{i}" for i in range(12)]
            res = harness.execute(
                base,
                "demo",
                "apply",
                at=plan["rev"],
                actions=[
                    {
                        "op": "close",
                        "file": "rounds/R001/record.md",
                        "progress": False,
                        "failure_modes": ["vacuous-concrete-bound", "qrom-o2h-loss"],
                        "prover_directives": many_dirs,
                    }
                ],
            )
            self.assertTrue(res["ok"])
            st = harness.execute(base, "demo", "status")["state"]
            self.assertEqual(len(st["directives"]["prover"]), 8)
            self.assertEqual(st["directives"]["prover"][-1], "directive-11")
            self.assertEqual(st["failure_ledger"]["vacuous-concrete-bound"], 1)

    def test_brief_prunes_researcher_files_and_crypto_contract_enforced(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root, plan = self._bootstrap_research(base)
            rev = plan["rev"]

            # Register a ROM lemma L01@1 with crypto_contract.
            _write(root, "proofs/L01.md", "ROM lemma\n")
            _write(root, "reviews/L01-ver.md", "Verified ROM lemma\n")
            _write(root, "rounds/R001/brief-A.md", "Isolated route brief A\n")

            res = harness.execute(
                base,
                "demo",
                "apply",
                at=rev,
                actions=[
                    {
                        "op": "register",
                        "id": "L01@1",
                        "deps": ["S01@1"],
                        "file": "proofs/L01.md",
                        "author": "auth-l1",
                        "summary": "ROM reprogramming helper",
                        "crypto_contract": {
                            "model": "rom",
                            "assumptions": ["MLWE"],
                            "security_notion": "OW-CPA",
                            "bound_type": "asymptotic",
                        },
                        "verification": {"file": "reviews/L01-ver.md", "context": "ver-l1", "independent": True},
                    },
                    {"op": "begin", "routes": {"A": "C01@1"}, "briefs": {"A": "rounds/R001/brief-A.md"}},
                ],
            )
            rev = res["rev"]

            # Researcher packet with brief_file must NOT re-dump sources/s1.md or proofs/L01.md in allowed_files!
            pkt = harness.pack(base, "demo", "researcher", round_id="R001", route="A")
            self.assertTrue(pkt["ok"])
            self.assertEqual(set(pkt["allowed_files"]), {"topics/t1.md", "rounds/R001/brief-A.md"})
            self.assertTrue(pkt["profile_checklist"])
            self.assertEqual(pkt["model_tier"], "deep")
            self.assertTrue(any(c["id"] == "L01@1" and c["contract"]["model"] == "rom" for c in pkt["context"]["ledger_cards"]))

            # Attempting to register a STANDARD-model lemma depending on ROM L01@1 must fail deterministically (0 token)!
            _write(root, "proofs/L02.md", "Standard lemma\n")
            _write(root, "reviews/L02-ver.md", "Verified\n")
            with self.assertRaisesRegex(ValueError, "模型静默降级"):
                harness.execute(
                    base,
                    "demo",
                    "apply",
                    at=rev,
                    actions=[
                        {
                            "op": "register",
                            "id": "L02@1",
                            "deps": ["L01@1"],
                            "file": "proofs/L02.md",
                            "author": "auth-l2",
                            "crypto_contract": {
                                "model": "standard",
                                "assumptions": ["MLWE"],
                                "security_notion": "IND-CCA2",
                                "bound_type": "asymptotic",
                            },
                            "verification": {"file": "reviews/L02-ver.md", "context": "ver-l2", "independent": True},
                        }
                    ],
                )

    def test_role_sliced_referee_and_incremental_revise_carryover(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root, plan = self._bootstrap_research(base)
            rev = plan["rev"]

            # Complete a passing round R001 with A passing and B fatally failing -> cross sees ONLY A!
            for rel, txt in (
                ("rounds/R001/A.md", "Proof A"),
                ("rounds/R001/B.md", "Proof B"),
                ("rounds/R001/A-p.md", "A proof ok"),
                ("rounds/R001/A-a.md", "A adv ok"),
                ("rounds/R001/B-p.md", "B proof fatal"),
                ("rounds/R001/cross.md", "Cross A ok"),
                ("rounds/R001/rec.md", "Closed"),
                ("novelty/C01.md", "C01 novelty clear"),
                ("proofs/L01.md", "Core lemma L01"),
                ("reviews/L01.md", "Verified L01"),
            ):
                _write(root, rel, txt)

            res = harness.execute(
                base,
                "demo",
                "apply",
                at=rev,
                actions=[
                    {
                        "op": "register",
                        "id": "L01@1",
                        "deps": ["S01@1"],
                        "file": "proofs/L01.md",
                        "author": "auth-l",
                        "verification": {"file": "reviews/L01.md", "context": "ver-l", "independent": True},
                    },
                    {"op": "begin", "routes": {"A": "C01@1", "B": "C02@1"}},
                    {"op": "step", "step": "A.draft", "file": "rounds/R001/A.md", "context": "a-dr", "deps": ["L01@1"]},
                    {"op": "step", "step": "B.draft", "file": "rounds/R001/B.md", "context": "b-dr", "deps": ["S01@1"]},
                    {"op": "step", "step": "A.proof", "file": "rounds/R001/A-p.md", "context": "a-pr", "independent": True, "pass": True},
                    {"op": "step", "step": "B.proof", "file": "rounds/R001/B-p.md", "context": "b-pr", "independent": True, "pass": False, "fatal": True},
                    {"op": "step", "step": "A.adversary", "file": "rounds/R001/A-a.md", "context": "a-ad", "independent": True, "pass": True},
                ],
                with_plan=True,
            )
            self.assertEqual(res["stage"], "round_cross")
            cross_pkt = harness.pack(base, "demo", "cross", round_id="R001")
            self.assertEqual(list(cross_pkt["context"]["candidate_drafts"]), ["A"])
            self.assertEqual(cross_pkt["context"]["rejected_routes"], ["B"])

            # Finish round, register C01@1, lock internal venue, outline (no separate analysis!), write, preflight (no separate editor!), M01@1.
            for rel, txt in (
                ("reviews/c01-sig.md", "Significant"),
                ("venue/target.md", "Internal"),
                ("venue/tpl.md", "Template"),
                ("venue/opts.md", "Options"),
                ("venue/check.md", "Policy ok"),
                ("paper/outline.md", "Outline + style"),
                ("paper/notation.md", "Notation"),
                ("paper/out-rev.md", "Outline approved"),
                ("paper/v1/main.log", "Output written on main.pdf (6 pages).\n"),
                ("paper/v1/visual.md", "Visual + editorial ok"),
            ):
                _write(root, rel, txt)
            _write(
                root,
                "paper/v1/main.tex",
                r"\documentclass{article}\begin{document}\section{Introduction}Bound $2^{-128}$.\begin{theorem}\label{thm:c1}Safe.\end{theorem}\end{document}",
            )
            _write(root, "paper/v1/claims.json", json.dumps([{"node": "C01@1", "label": "thm:c1"}]))
            _write_pdf(root, "paper/v1/main.pdf", "v1")

            with mock.patch.object(publication.subprocess, "run", side_effect=_fake_pdfinfo_run):
                plan = harness.execute(
                    base,
                    "demo",
                    "apply",
                    at=res["rev"],
                    actions=[
                        {"op": "step", "step": "cross", "file": "rounds/R001/cross.md", "context": "cr-1", "independent": True, "verdicts": {"A": True}},
                        {"op": "close", "file": "rounds/R001/rec.md", "progress": True},
                        {
                            "op": "register",
                            "id": "C01@1",
                            "deps": ["L01@1"],
                            "file": "rounds/R001/A.md",
                            "round": "R001",
                            "route": "A",
                            "performance": False,
                            "covers": ["给出非零错误下的紧致归约"],
                            "novelty": {
                                "claim": "C01@1",
                                "file": "novelty/C01.md",
                                "context": "nov-c1",
                                "independent": True,
                                "decision": "clear",
                                "sources": ["S01@1"],
                                "layers": {"direct": "a", "specialization": "b", "transform": "c", "composition": "d", "residual": "e"},
                                "scope": "完整查新",
                                "paths": [{"kind": "direct", "source": "S01@1", "locator": "p1", "mapping": "m", "result": "blocked", "gap": "g"}],
                            },
                        },
                        {"op": "subgoal", "id": "G01", "title": "证明核心重编程引理", "status": "verified", "evidence": "L01@1", "locator": "Lemma 1"},
                        {"op": "significance", "target": "C01@1", "confidence": "high", "report": {"file": "reviews/c01-sig.md", "context": "sig-c1", "independent": True}},
                        {
                            "op": "venue_lock",
                            "version": "v1",
                            "claims": ["C01@1"],
                            "policy": {
                                "kind": "internal",
                                "identity": "Internal report",
                                "track": "research",
                                "stage": "draft",
                                "deadline": "rolling",
                                "rules": {"fallback": "internal"},
                                "pages": 12,
                                "class": "article",
                                "sections": [],
                                "anonymous": True,
                            },
                            "file": "venue/target.md",
                            "template": "venue/tpl.md",
                            "candidates": "venue/opts.md",
                            "author": "ven-1",
                            "report": {"file": "venue/check.md", "context": "pol-1", "independent": True},
                        },
                        {
                            "op": "outline",
                            "version": "o1",
                            "venue": "v1",
                            "author": "out-1",
                            "file": "paper/outline.md",
                            "notation": "paper/notation.md",
                            "sections": [{"title": "Introduction", "pages": 6, "claims": ["C01@1"], "required": True, "rules": ["fallback"]}],
                        },
                        {"op": "outline_review", "version": "o1", "approved": True, "report": {"file": "paper/out-rev.md", "context": "or-1", "independent": True}},
                        {"op": "write", "outline": "o1", "venue": "v1", "claims": ["C01@1"], "target": "Internal report", "file": "venue/target.md"},
                        {
                            "op": "preflight",
                            "id": "M01@1",
                            "author": "writer-1",
                            "source": "paper/v1/main.tex",
                            "pdf": "paper/v1/main.pdf",
                            "log": "paper/v1/main.log",
                            "mapping": "paper/v1/claims.json",
                            "visual": {"file": "paper/v1/visual.md", "context": "vis-1", "independent": True},
                        },
                        {"op": "manuscript", "id": "M01@1", "author": "writer-1", "pdf": "paper/v1/main.pdf", "source": "paper/v1/main.tex"},
                    ],
                    with_plan=True,
                )
            self.assertEqual(plan["stage"], "blind_review")

            # Verify role-sliced referee packets!
            pkt_fit = harness.pack(base, "demo", "referee", target="M01@1", referee_role="fit")
            pkt_wrt = harness.pack(base, "demo", "referee", target="M01@1", referee_role="writing")
            pkt_cor = harness.pack(base, "demo", "referee", target="M01@1", referee_role="correctness")
            self.assertNotIn("proofs/L01.md", pkt_fit["allowed_files"])
            self.assertNotIn("proofs/L01.md", pkt_wrt["allowed_files"])
            self.assertIn("proofs/L01.md", pkt_cor["allowed_files"])
            self.assertEqual(pkt_cor["model_tier"], "deep")
            self.assertEqual(pkt_fit["model_tier"], "standard")

            # Submit 4 reviews on M01@1: correctness/novelty/fit cleared, writing NOT cleared -> revise!
            for r in ("correctness", "novelty", "fit", "writing"):
                _write(root, f"reviews/v1/{r}.md", f"Review {r} v1\n")
            plan = harness.execute(
                base,
                "demo",
                "apply",
                at=plan["rev"],
                actions=[
                    {"op": "review", "id": "M01@1", "role": "correctness", "cleared": True, "report": {"file": "reviews/v1/correctness.md", "context": "ref-c1", "independent": True}},
                    {"op": "review", "id": "M01@1", "role": "novelty", "cleared": True, "report": {"file": "reviews/v1/novelty.md", "context": "ref-n1", "independent": True}},
                    {"op": "review", "id": "M01@1", "role": "fit", "cleared": True, "report": {"file": "reviews/v1/fit.md", "context": "ref-f1", "independent": True}},
                    {
                        "op": "review",
                        "id": "M01@1",
                        "role": "writing",
                        "cleared": False,
                        "issues": [{"id": "W1", "location": "Sec 1", "severity": "major", "resolution": ""}],
                        "report": {"file": "reviews/v1/writing.md", "context": "ref-w1", "independent": True},
                    },
                    {"op": "revise", "reason": "润色引言措辞"},
                ],
                with_plan=True,
            )
            self.assertEqual(plan["stage"], "write_manuscript")

            # Produce M02@1 with PROSE-ONLY change -> correctness & novelty automatically carried over!
            _write(
                root,
                "paper/v2/main.tex",
                r"\documentclass{article}\begin{document}\section{Introduction}Polished prose, bound $2^{-128}$.\begin{theorem}\label{thm:c1}Safe.\end{theorem}\end{document}",
            )
            _write(root, "paper/v2/claims.json", json.dumps([{"node": "C01@1", "label": "thm:c1"}]))
            _write(root, "paper/v2/main.log", "Output written on main.pdf (6 pages).\n")
            _write(root, "paper/v2/visual.md", "Visual v2 ok")
            _write_pdf(root, "paper/v2/main.pdf", "v2")

            with mock.patch.object(publication.subprocess, "run", side_effect=_fake_pdfinfo_run):
                plan = harness.execute(
                    base,
                    "demo",
                    "apply",
                    at=plan["rev"],
                    actions=[
                        {
                            "op": "preflight",
                            "id": "M02@1",
                            "author": "writer-2",
                            "source": "paper/v2/main.tex",
                            "pdf": "paper/v2/main.pdf",
                            "log": "paper/v2/main.log",
                            "mapping": "paper/v2/claims.json",
                            "visual": {"file": "paper/v2/visual.md", "context": "vis-2", "independent": True},
                        },
                        {"op": "manuscript", "id": "M02@1", "author": "writer-2", "pdf": "paper/v2/main.pdf", "source": "paper/v2/main.tex"},
                    ],
                    with_plan=True,
                )
            # Only fit and writing need re-review; correctness & novelty were deterministically carried over!
            self.assertEqual(plan["stage"], "blind_review")
            self.assertEqual([t["referee_role"] for t in plan["tasks"]], ["fit", "writing"])

            # Clear fit & writing -> finish succeeds and reaches ready!
            for rel, txt in (
                ("reviews/v2/fit.md", "Fit v2 ok"),
                ("reviews/v2/writing.md", "Writing v2 ok"),
                ("reviews/v2/summary.md", "Summary"),
                ("reviews/v2/disclosure.md", "AI disclosure"),
                ("reviews/v2/policy.md", "Policy"),
                ("reviews/v2/responses.md", "Responses"),
                ("reviews/v2/final.md", "Final audit"),
            ):
                _write(root, rel, txt)

            with mock.patch.object(publication.subprocess, "run", side_effect=_fake_pdfinfo_run):
                plan = harness.execute(
                    base,
                    "demo",
                    "apply",
                    at=plan["rev"],
                    actions=[
                        {"op": "review", "id": "M02@1", "role": "fit", "cleared": True, "report": {"file": "reviews/v2/fit.md", "context": "ref-f2", "independent": True}},
                        {"op": "review", "id": "M02@1", "role": "writing", "cleared": True, "report": {"file": "reviews/v2/writing.md", "context": "ref-w2", "independent": True}},
                        {
                            "op": "finish",
                            "id": "M02@1",
                            "summary": "reviews/v2/summary.md",
                            "disclosure": "reviews/v2/disclosure.md",
                            "policy_review": "reviews/v2/policy.md",
                            "responses": "reviews/v2/responses.md",
                            "assessment": {"technical": "已证", "novelty": "已查", "experiments": "无", "formal": "无", "risks": []},
                            "checks": {k: True for k in harness.evidence.__globals__["FINAL"]},
                            "report": {"file": "reviews/v2/final.md", "context": "aud-1", "independent": True},
                        },
                    ],
                    with_plan=True,
                )
            self.assertEqual(plan["stage"], "ready_for_human")
            # Journal verifies cleanly!
            ver = harness.execute(base, "demo", "verify")
            self.assertTrue(ver["ok"])

    def test_math_changed_revision_forces_full_4_referee_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root, plan = self._bootstrap_research(base)
            for rel, txt in (
                ("rounds/R001/A.md", "Proof A"),
                ("rounds/R001/A-p.md", "A proof ok"),
                ("rounds/R001/A-a.md", "A adv ok"),
                ("rounds/R001/cross.md", "Cross A ok"),
                ("rounds/R001/rec.md", "Closed"),
                ("novelty/C01.md", "C01 novelty clear"),
                ("proofs/L01.md", "Core lemma L01"),
                ("reviews/L01.md", "Verified L01"),
                ("reviews/c01-sig.md", "Significant"),
                ("venue/target.md", "Internal"),
                ("venue/tpl.md", "Template"),
                ("venue/opts.md", "Options"),
                ("venue/check.md", "Policy ok"),
                ("paper/outline.md", "Outline"),
                ("paper/notation.md", "Notation"),
                ("paper/out-rev.md", "Outline approved"),
                ("paper/v1/main.log", "Output written on main.pdf (6 pages).\n"),
                ("paper/v1/visual.md", "Visual ok"),
                ("paper/v2/main.log", "Output written on main.pdf (6 pages).\n"),
                ("paper/v2/visual.md", "Visual v2 ok"),
            ):
                _write(root, rel, txt)
            _write(
                root,
                "paper/v1/main.tex",
                r"\documentclass{article}\begin{document}\section{Introduction}Bound $2^{-128}$.\begin{theorem}\label{thm:c1}Safe.\end{theorem}\end{document}",
            )
            _write(root, "paper/v1/claims.json", json.dumps([{"node": "C01@1", "label": "thm:c1"}]))
            _write_pdf(root, "paper/v1/main.pdf", "v1")
            for r in ("correctness", "novelty", "fit", "writing"):
                _write(root, f"reviews/v1/{r}.md", f"Review {r} v1\n")

            with mock.patch.object(publication.subprocess, "run", side_effect=_fake_pdfinfo_run):
                plan = harness.execute(
                    base,
                    "demo",
                    "apply",
                    at=plan["rev"],
                    actions=[
                        {"op": "register", "id": "L01@1", "deps": ["S01@1"], "file": "proofs/L01.md", "author": "al", "verification": {"file": "reviews/L01.md", "context": "vl", "independent": True}},
                        {"op": "begin", "routes": {"A": "C01@1"}},
                        {"op": "step", "step": "A.draft", "file": "rounds/R001/A.md", "context": "ad", "deps": ["L01@1"]},
                        {"op": "step", "step": "A.proof", "file": "rounds/R001/A-p.md", "context": "ap", "independent": True, "pass": True},
                        {"op": "step", "step": "A.adversary", "file": "rounds/R001/A-a.md", "context": "aa", "independent": True, "pass": True},
                        {"op": "step", "step": "cross", "file": "rounds/R001/cross.md", "context": "cr", "independent": True, "verdicts": {"A": True}},
                        {"op": "close", "file": "rounds/R001/rec.md", "progress": True},
                        {
                            "op": "register",
                            "id": "C01@1",
                            "deps": ["L01@1"],
                            "file": "rounds/R001/A.md",
                            "round": "R001",
                            "route": "A",
                            "performance": False,
                            "covers": ["给出非零错误下的紧致归约"],
                            "novelty": {
                                "claim": "C01@1",
                                "file": "novelty/C01.md",
                                "context": "nc1",
                                "independent": True,
                                "decision": "clear",
                                "sources": ["S01@1"],
                                "layers": {"direct": "a", "specialization": "b", "transform": "c", "composition": "d", "residual": "e"},
                                "scope": "完整查新",
                                "paths": [{"kind": "direct", "source": "S01@1", "locator": "p1", "mapping": "m", "result": "blocked", "gap": "g"}],
                            },
                        },
                        {"op": "subgoal", "id": "G01", "title": "证明核心重编程引理", "status": "verified", "evidence": "L01@1", "locator": "Lemma 1"},
                        {"op": "significance", "target": "C01@1", "confidence": "high", "report": {"file": "reviews/c01-sig.md", "context": "sc1", "independent": True}},
                        {
                            "op": "venue_lock",
                            "version": "v1",
                            "claims": ["C01@1"],
                            "policy": {"kind": "internal", "identity": "Internal", "track": "research", "stage": "draft", "deadline": "rolling", "rules": {"fallback": "internal"}, "pages": 12, "class": "article", "sections": [], "anonymous": True},
                            "file": "venue/target.md",
                            "template": "venue/tpl.md",
                            "candidates": "venue/opts.md",
                            "author": "v1",
                            "report": {"file": "venue/check.md", "context": "p1", "independent": True},
                        },
                        {"op": "outline", "version": "o1", "venue": "v1", "author": "o1", "file": "paper/outline.md", "notation": "paper/notation.md", "sections": [{"title": "Introduction", "pages": 6, "claims": ["C01@1"], "required": True, "rules": ["fallback"]}]},
                        {"op": "outline_review", "version": "o1", "approved": True, "report": {"file": "paper/out-rev.md", "context": "or1", "independent": True}},
                        {"op": "write", "outline": "o1", "venue": "v1", "claims": ["C01@1"], "target": "Internal", "file": "venue/target.md"},
                        {"op": "preflight", "id": "M01@1", "author": "w1", "source": "paper/v1/main.tex", "pdf": "paper/v1/main.pdf", "log": "paper/v1/main.log", "mapping": "paper/v1/claims.json", "visual": {"file": "paper/v1/visual.md", "context": "vis1", "independent": True}},
                        {"op": "manuscript", "id": "M01@1", "author": "w1", "pdf": "paper/v1/main.pdf", "source": "paper/v1/main.tex"},
                        {"op": "review", "id": "M01@1", "role": "correctness", "cleared": True, "report": {"file": "reviews/v1/correctness.md", "context": "rc1", "independent": True}},
                        {"op": "review", "id": "M01@1", "role": "novelty", "cleared": True, "report": {"file": "reviews/v1/novelty.md", "context": "rn1", "independent": True}},
                        {"op": "review", "id": "M01@1", "role": "fit", "cleared": True, "report": {"file": "reviews/v1/fit.md", "context": "rf1", "independent": True}},
                        {"op": "review", "id": "M01@1", "role": "writing", "cleared": False, "issues": [{"id": "W1", "location": "Sec 1", "severity": "major", "resolution": ""}], "report": {"file": "reviews/v1/writing.md", "context": "rw1", "independent": True}},
                        {"op": "revise", "reason": "修改引言"},
                    ],
                    with_plan=True,
                )

                # Sneak a math change ($2^{-128}$ -> $2^{-80}$) into M02@1 -> must force FULL 4-referee review!
                _write(
                    root,
                    "paper/v2/main.tex",
                    r"\documentclass{article}\begin{document}\section{Introduction}Bound $2^{-80}$.\begin{theorem}\label{thm:c1}Safe.\end{theorem}\end{document}",
                )
                _write(root, "paper/v2/claims.json", json.dumps([{"node": "C01@1", "label": "thm:c1"}]))
                _write_pdf(root, "paper/v2/main.pdf", "v2-math")
                plan = harness.execute(
                    base,
                    "demo",
                    "apply",
                    at=plan["rev"],
                    actions=[
                        {"op": "preflight", "id": "M02@1", "author": "w2", "source": "paper/v2/main.tex", "pdf": "paper/v2/main.pdf", "log": "paper/v2/main.log", "mapping": "paper/v2/claims.json", "visual": {"file": "paper/v2/visual.md", "context": "vis2", "independent": True}},
                        {"op": "manuscript", "id": "M02@1", "author": "w2", "pdf": "paper/v2/main.pdf", "source": "paper/v2/main.tex"},
                    ],
                    with_plan=True,
                )
            self.assertEqual([t["referee_role"] for t in plan["tasks"]], ["correctness", "novelty", "fit", "writing"])

    def test_legacy_contract_4_journal_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            harness.make(base, "legacy")
            root = base / "legacy"
            # Manually craft a contract=4 event to verify 100% backward replay compatibility.
            j = storage.parse((root / storage.JOURNAL).read_text(encoding="utf-8"))
            action = {"op": "scope", "domain": "格密码", "profiles": ["lattice"], "user": "历史测试"}
            rec = {
                "rev": 1,
                "time": storage.stamp(),
                "contract": 4,
                "action": action,
                "files": {},
                "prev": j["tip"],
            }
            j["tip"] = storage.checksum(rec)
            j["events"].append(rec)
            storage.atomic(root / storage.JOURNAL, storage.encode(j) + "\n")
            sync_res = harness.execute(base, "legacy", "sync", at=1)
            self.assertTrue(sync_res["ok"])
            ver = harness.execute(base, "legacy", "verify")
            self.assertTrue(ver["ok"])
            self.assertEqual(ver["rev"], 1)


if __name__ == "__main__":
    unittest.main()
