import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from checks import audit_manuscript_files, discourse_audit


class Discourse(unittest.TestCase):
    def test_all_categories(self):
        phrase = "The closed right endpoint is included in the range of the evaluation. Latency falls by 12.3%."
        paragraph = "We compare these methods under a common definition and explain the limitations of each result in the same context."
        files = {"main.tex": r"\begin{abstract}"+phrase+r"\end{abstract}\section{Introduction}"+paragraph+
                 "\n\n"+phrase+r"\input{related}\section{Conclusion}"+phrase,
                 "related.tex": r"\section{Related Work}"+paragraph+"\n\n"+r"""
XYZ is unknown. We make several important contributions.
We also show that it works. We also show that it scales. We also show that it runs.
The public-key setting differs from a public key.
$n$ denotes length. $n$ denotes count."""}
        result = " ".join(discourse_audit(files))
        for code in ("abstract-echo","paragraph","number","term","acronym","symbol","opening","vague","phrase"):
            self.assertIn("["+code+"]", result)
        self.assertIn("related.tex:", result)

    def test_advisory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"a.tex").write_text("\\section{Introduction}\nXYZ is unknown. % ignored ABC")
            result = audit_manuscript_files(root, "a.tex")
            self.assertTrue(result["ok"])
            self.assertEqual(result["summary"]["discourse_warnings"], 1)
            self.assertIn("a.tex:2:", str(result["warnings"]))

    def test_clean(self):
        self.assertFalse(discourse_audit({"a.tex":r"""
\section{Introduction}A central processing unit (CPU) is available. The CPU runs the test.
\begin{table}XYZ\end{table} $x$ denotes length. $x$ denotes length.
\section{Conclusion}Further work will examine different inputs."""}))

class Visual(unittest.TestCase):
    def test_unlocated(self):
        from crypto_checks.visual_pages import visual_plan
        for env in ("aligned", "alignedat", "split", "cases", "array", "tabular", "tabularx",
                    "algorithm", "algorithmic", "figure*", "table*", "longtable", "align*", "equation"):
            tex = r"\begin{%s}a\end{%s}" % (env, env)
            self.assertEqual(visual_plan({"a.tex":tex}, 15)["coverage"], "full", env)
        for tex in (r"\[\begin{aligned}a&=b\end{aligned}\]",r"\resizebox{1cm}{!}{x}",
                    r"\scalebox{2}{text}", r"\includegraphics{a}", "$$a+b$$"):
            self.assertEqual(visual_plan({"a.tex":tex}, 15)["coverage"], "full", tex)

    def test_synctex_and_aux(self):
        import gzip
        from crypto_checks.visual_pages import visual_plan, read_sync
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            path = root/"main.synctex.gz"
            with gzip.open(path,"wt") as out:
                out.write("Input:1:./chapter.tex\n{4\n(1,2:345,5:12,2,3\n}4\n")
            sync = read_sync(path, {"chapter.tex":root/"chapter.tex"}, 15)
            files = {"chapter.tex":"Text\n"+r"\[\begin{aligned}a&=b\end{aligned}\]"}
            result = visual_plan(files, 15, sync=sync, limit=1)
            self.assertEqual(result["visual_priority_pages"], [1,4,15])
            self.assertIn("wide-equation", result["visual_reasons"]["4"])
            self.assertEqual(result["coverage"], "risk-based")
            path.write_bytes(b"not-gzip")
            self.assertFalse(read_sync(path, {}, 15))
        tex = r"\begin{figure*}\includegraphics{a}\label{fig:x}\end{figure*}"
        result = visual_plan({"a.tex":tex}, 9, r"\newlabel{fig:x}{{1}{6}}", limit=2)
        self.assertIn("includegraphics", result["visual_reasons"]["6"])
        self.assertEqual(result["visual_priority_pages"], [1,6,9])

    def test_receipt(self):
        from crypto_checks.visual_pages import report_pages
        sha = "a"*64
        header = f"PDF-SHA256: {sha}\nPages: "
        self.assertEqual(report_pages(header+"1,3,5", sha, [1,3,5], 5), [1,3,5])
        for invalid in ("Visual OK", header+"1,5", header+"1,3,5,8", header+"1,3,3,5",
                        header.replace(sha,"b"*64)+"1,3,5"):
            with self.assertRaises(ValueError):
                report_pages(invalid, sha, [1,3,5], 5)
