import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from crypto_checks.writing_hygiene import de_ai_hygiene


class Hygiene(unittest.TestCase):
    def test_tex_inputs(self):
        import tempfile
        from checks import audit_manuscript_files
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "main.tex").write_text(
                r"\documentclass{article}\begin{document}\input{body}\end{document}", encoding="utf8")
            for sample, ok in [(r"\begin{proof}Use $k!\!$.\end{proof}", True),
                               ("HTTP 429", False), (r"speedup by -1\%", False),
                               (r"\section{Theorem 2}", True)]:
                (root / "body.tex").write_text("% HTTP 403\n"+sample, encoding="utf8")
                result = audit_manuscript_files(root, "main.tex")
                self.assertEqual(result["ok"], ok, result)
                if "Theorem" in sample:
                    self.assertIn("body.tex:2:", str(result["warnings"]))

    def test_block(self):
        for phrase in (r"HTTP 403|HTTP 404|HTTP 429|rate-limited|automated retrieval|web scraping|"
                       r"should be manually verified by the authors|prior to external conference submission|"
                       r"by human authors|before external submission|ok=\mathsf{true}|vacuous=false|"
                       r"CryptoScholar|harness.py|X02@1|strictly non-negative|strictly non-positive|"
                       r"speedup of -2|faster by −3|–2.1\% signing speedup|divmod(|itertools.|json.loads|pytest|"
                       r"collision-free notation|de-duplicated symbols|honest limitations|Standard Model vs. ROM Discipline|"
                       r"\begin{lemma}Impossible!\end{lemma}").split("|"):
            self.assertTrue(de_ai_hygiene({"bad.tex": phrase})[0], phrase)

    def test_warnings(self):
        for phrase in [r"\subsection{Lemma 2}", r"-0.00\%", "$-0.0$", "Surprisingly, Crucially,",
                       "---", r"0.0000\%", r"\section{Conclusion}0.1234 0.1234",
                       r"\begin{abstract}" + "word "*261 + r"\end{abstract}",
                       r"\begin{abstract}--- --- ---\end{abstract}" + " word"*1000]:
            issues, warnings = de_ai_hygiene({"warn.tex": "\n"+phrase})
            self.assertFalse(issues)
            self.assertIn("warn.tex:2:", str(warnings), phrase)

    def test_clean(self):
        self.assertEqual(de_ai_hygiene({"clean.tex": r"\begin{proof}$k!\!n! 2! (\ell)!$ Non-negative. Speedup of 2\%. $-0.01$\end{proof}"}), ([], []))

class Venue(unittest.TestCase):
    def test_target_draft_rejections(self):
        from checks import venue_policy
        policy = dict(kind="target_draft", identity="PKC", track="research", stage="draft",
                      deadline="next-cycle-tbd", pages=20, anonymous=True, sections=["Introduction"],
                      rules=dict(pending=["CFP"], evidence=dict(domain="public-key", formal="none",
                                 theory="incremental", empirical="dp", pareto=0)))
        policy["class"] = "llncs"
        venue_policy(policy, "")
        for field, bad in (("class","article"), ("identity","Internal"), ("anonymous",False),
                           ("deadline","rolling"), ("pages",26), ("sections",[])):
            with self.assertRaises(ValueError):
                venue_policy({**policy, field: bad}, "")

    def test_advice(self):
        from crypto_checks.novelty_venue import advise_venue
        for domain, theory, empirical, expected in (
            ("public-key", "incremental", "dp", "PKC"),
            ("public-key", "lower_bound", "math", "ASIACRYPT"),
            ("implementation", "incremental", "AVX2", "CHES/TCHES"),
            ("foundations", "framework", "math", "Journal of Cryptology"),
        ):
            decision = advise_venue(dict(theory=theory, pareto=0, empirical=empirical, formal="none", domain=domain))
            self.assertEqual(decision["primary"], expected)
            self.assertEqual(len(decision["alternatives"]), 2)
