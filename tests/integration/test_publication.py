"""Compile only this synthetic manuscript, never project or external TeX."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import archives
import publication
from checks import evidence
from crypto_checks.visual_pages import read_sync

MAIN = r"""\documentclass[10pt]{article}
\usepackage{amsmath}
\newtheorem{theorem}{Theorem}
\title{A reproducible typesetting fixture}
\author{Anonymous}
\begin{document}
\maketitle
\begin{abstract}An elementary identity illustrates the layout.\end{abstract}
\section{Introduction}
See Theorem~\ref{thm:example}, Table~\ref{tab:test}, and \cite{example}.
\begin{theorem}\label{thm:example}Addition is commutative.\end{theorem}
\clearpage
\input{chapter}
\clearpage
\section{Conclusion}
The comparison uses the same units.
\bibliographystyle{plain}
\bibliography{references}
\end{document}
"""
CHAPTER = r"""\section{Example}
This page deliberately contains no risky content.
\clearpage
\section{Calculation}
\[
\begin{aligned}
a+b &= b+a \\
    &= a+b
\end{aligned}
\]
\clearpage
\section{Tables}
\begin{table}[ht]
\centering
\caption{Small integer values}\label{tab:test}
\begin{tabular}{lr}Sample & Value\\ First & 1\\ Second & 2\end{tabular}
\end{table}
\clearpage
\section{Illustration}
\begin{figure}[ht]
\centering
\begin{picture}(100,25)\put(0,0){\framebox(100,25){Example}}\end{picture}
\caption{A framed example}\label{fig:test}
\end{figure}
"""
BIB = "@book{example,author={Fixture, A.},title={Illustrative Examples},year={1900},publisher={Test}}\n"


def run(root, *cmd):
    result = subprocess.run(cmd, cwd=root, capture_output=True, timeout=45)
    out = (result.stdout + result.stderr).decode(errors="replace")
    if result.returncode:
        if "fresh TeX installation" in out or "File " in out and ".sty' not found" in out:
            raise unittest.SkipTest("Local TeX configuration or dependency unavailable: "+out[-300:])
        raise AssertionError(f"{cmd[0]} failed: {out[-900:]}")
    return out


def compile_paper(root):
    options = ["-synctex=1", "-no-shell-escape", "-interaction=nonstopmode", "-halt-on-error"]
    if "miktex" in shutil.which("pdflatex").lower():
        options.insert(0, "--disable-installer")
    run(root, "pdflatex", *options, "main.tex")
    run(root, "bibtex", "main")
    for _ in range(2):
        run(root, "pdflatex", *options, "main.tex")


class Publication(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        missing = [cmd for cmd in ("pdflatex","bibtex","pdfinfo","pdftoppm","pdftotext") if not shutil.which(cmd)]
        if missing:
            raise unittest.SkipTest("Missing: "+", ".join(missing))
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = root = Path(tmp.name).resolve()
        for name, body in (("main.tex",MAIN), ("chapter.tex",CHAPTER), ("references.bib",BIB)):
            (root/name).write_text(body, encoding="utf8")
        mapping = [dict(node="C01@1", label="thm:example", type="theorem", statement_id="identity",
                        evidence=[], assumptions=[], locations=["Introduction"])]
        (root/"claims.json").write_text(json.dumps(mapping), encoding="utf8")
        compile_paper(root)
        cls.policy = dict(kind="internal", identity="Fixture", pages=6, anonymous=True,
                          sections=["Introduction"], options=["10pt"], **{"class":"article"})
        cls.item = dict(source="main.tex", pdf="main.pdf", log="main.log", mapping="claims.json", visual_limit=4)
        cls.state = dict(venue=dict(policy=cls.policy, version="test"), writing=dict(claims=["C01@1"]),
                         nodes={"C01@1":dict(deps=[], file="main.tex")})
        cls.result = publication.preflight(root, cls.state, cls.item, strict=True)

    def test_latex_compile(self):
        self.assertTrue(self.result["ok"], self.result["issues"])
        self.assertIn("chapter.tex", self.result["checked_files"])
        self.assertIn("references.bib", self.result["checked_files"])
        self.assertIn("Illustrative Examples", (self.root/"main.bbl").read_text())
        self.assertNotIn("undefined", (self.root/"main.log").read_text(errors="replace"))

    def test_pdf_metadata(self):
        self.assertEqual(self.result["summary"]["pages"], 6)
        self.assertTrue(self.result["summary"]["pdf_author_clear"])
        text = run(self.root, "pdftotext", "main.pdf", "-")
        self.assertIn("Theorem 1", text)
        self.assertNotIn("??", text)

    def test_anonymous_metadata_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            for name in ("chapter.tex", "references.bib", "claims.json"):
                shutil.copyfile(self.root/name, root/name)
            (root/"main.tex").write_text(MAIN.replace(r"\begin{document}",
                                         r"\begin{document}\pdfinfo{/Author (Example Author)}"))
            compile_paper(root)
            result = publication.preflight(root, self.state, self.item, strict=True)
            self.assertFalse(result["ok"])
            self.assertFalse(result["summary"]["pdf_author_clear"])
            self.assertIn("PDF 作者信息未清除", result["issues"])

    def test_visual_pages(self):
        sync = read_sync(self.root/"main.synctex.gz", {"chapter.tex":self.root/"chapter.tex"}, 6)
        self.assertTrue(sync)
        self.assertIn("wide-equation", self.result["visual_reasons"].get("3", []), self.result["visual_reasons"])
        self.assertEqual(self.result["visual_priority_pages"], [1,3,4,5,6])
        self.assertIn("table", self.result["visual_reasons"]["4"])
        self.assertIn("figure", self.result["visual_reasons"]["5"])
        self.assertEqual(self.result["coverage"], "risk-based")
        for page in self.result["visual_priority_pages"]:
            run(self.root, "pdftoppm", "-f", str(page), "-l", str(page), "-singlefile", "-png",
                "-scale-to","256","main.pdf",f"page-{page}")
            self.assertTrue((self.root/f"page-{page}.png").read_bytes().startswith(b"\x89PNG"))

    def test_template_policy(self):
        for change in (dict(pages=5), dict(options=["12pt"]), {"class":"llncs"}):
            state = dict(self.state, venue=dict(policy={**self.policy, **change}))
            self.assertFalse(publication.preflight(self.root, state, self.item, strict=True)["ok"])

    def test_bundle_roundtrip(self):
        folder = self.root/"bundle"
        folder.mkdir()
        names = self.result["checked_files"]+["claims.json"]
        files = {name:evidence(self.root,name) for name in names}
        internal = dict(files)
        anonymous = {"main.pdf":files["main.pdf"]}
        final = dict(packages=dict(internal=internal,anonymous=anonymous), eligibility="internal-only",assessment={})
        state = dict(self.state, final=final, manuscript="M01@1", outline={}, nodes=dict(self.state["nodes"]))
        state["nodes"]["M01@1"] = dict(pdf="main.pdf", preflight=self.item, deps=["C01@1"])
        receipt = archives.build_archives(self.root, state, files, {}, folder)
        self.assertTrue(archives.verify_bundle(folder, receipt["sha256"])["ok"])
        rebuild = self.root/"rebuild"
        with zipfile.ZipFile(folder/"internal.zip") as bundle:
            for name in ("main.tex","chapter.tex","references.bib"):
                bundle.extract(name,rebuild)
        compile_paper(rebuild)
        self.assertEqual(run(self.root,"pdftotext","main.pdf","-"), run(rebuild,"pdftotext","main.pdf","-"))
