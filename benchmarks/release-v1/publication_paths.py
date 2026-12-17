"""Compile two synthetic targets offline and submit their events to temporary journals."""

import json
import zipfile
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))
import test_harness as f
import harness
from profile_fixture import profile


def compile_paper(root, kind, extra):
    directory = root / kind
    directory.mkdir(exist_ok=True)
    journal = kind == "journal"
    source = r"""\documentclassOPTIONS{article}
\renewcommand{\bfdefault}{m}
\begin{document}
\begin{abstract}A synthetic result.\end{abstract}
\section{Introduction}
\subsection{Our Contributions}
The baseline counts all ordered pairs. We count pairs with unequal entries
in a finite set of size n. The resulting count is n(n-1).\label{result}
This counting exercise tests publication tooling and makes no novelty claim.
\subsection{Technical Overview}
For each of the n choices of the first entry, the second entry has exactly
n-1 choices. Different first entries give disjoint classes. This argument
assumes n is positive and does not cover weighted sampling.
EXTRA
\end{document}
"""
    body = (
        r"""\section{Data Availability}Synthetic data. For n=1 the count is zero. For larger n, removing the n diagonal
pairs from the n squared ordered pairs gives the same expression. This independent
count checks the boundary case and the general formula. No previously published version exists."""
        if journal
        else ""
    )
    if not journal:
        for n in range(2, 13):
            body += rf"\newpage Test case for n={n}. Direct count: {n} times {n - 1} equals {n * (n - 1)}. Diagonal check: {n * n} minus {n} equals {n * (n - 1)}."
    if extra:
        body += r"\newpage Excess material."
    if not journal:
        body += r"""\typeout{CS-BODY-END=\thepage}
\clearpage
\begin{thebibliography}{1}
\bibitem{sample} Synthetic reference.
\end{thebibliography}"""
    (directory / "main.tex").write_text(
        source.replace("OPTIONS", "[titlepage]" if journal else "").replace("EXTRA", body)
    )
    (directory / "claims.json").write_text(json.dumps([dict(node="C01@1", label="result")]))
    cmd = (
        ["tectonic", "--only-cached", "--keep-logs", "main.tex"]
        if shutil.which("tectonic")
        else ["pdflatex", "-no-shell-escape", "-halt-on-error", "main.tex"]
    )
    subprocess.run(cmd, cwd=directory, check=True, stdout=subprocess.DEVNULL, timeout=45)


def simulate(p):
    p.select()
    p.one_round()
    p.sources()
    p.commit(
        p.claim(), dict(op="significance", target="C01@1", report=f.report("value"), confidence="medium")
    )
    rule = dict(
        url="https://example.org",
        locator="section 1",
        checked="2020-01-01",
        confirmed=True,
        compatible=True,
        value="synthetic",
    )
    rules = dict.fromkeys(
        "scope registration format length content anonymity ai dual fees".split(), rule
    )
    for i, kind in enumerate(("conference", "journal"), 1):
        journal = kind == "journal"
        if journal:
            p.put("diff.md")
            p.commit(dict(op="retarget", reason="test switch", diff="diff.md"))
        claims = ["C01@1"]
        policy = dict(
            kind=kind,
            identity=kind,
            track="main",
            stage="submission",
            rules=rules,
            deadline="rolling" if journal else "2099-01-01T00:00:00+00:00",
            sections=["Data Availability"] if journal else [],
            pages=2 if journal else 12,
            abstract_words=6,
            page_scope="all" if journal else "body",
            source_bundle=not journal,
            title_page=journal,
            anonymous=True,
            options=["titlepage"] if journal else [],
            **{"class": "article"},
        )
        venue = kind + "/policy.md"
        sections = [
            dict(
                title=x,
                claims=claims,
                pages=1,
                required=True,
                rules=["content"],
                question="What is supported?",
                definitions="Synthetic model",
                conclusion="Test result",
                references=["S01@1"],
                evidence=claims,
            )
            for x in ["Introduction"] + policy["sections"]
        ]
        p.commit(
            dict(
                op="venue_lock",
                version=kind,
                claims=claims,
                policy=policy,
                profile=profile(),
                comparison=dict(
                    candidates=[
                        dict(
                            policy=policy,
                            scores=[5, 4, 3, 2, 0],
                            reasons=["scope", "evidence", "length", "schedule", "unknown"],
                        )
                    ]
                ),
                file=venue,
                template=kind + "/template.md",
                candidates="candidates.md",
                author="selector",
                report=f.report("check-" + kind),
            ),
            dict(
                op="outline",
                author="designer",
                version=kind,
                venue=kind,
                file=kind + "/outline.md",
                analysis="analysis.md",
                notation="symbols.md",
                sections=sections,
            ),
            dict(op="outline_review", version=kind, approved=True, report=f.report("reader-" + kind)),
            dict(op="write", claims=claims, target=kind, file=venue, venue=kind, outline=kind),
        )
        mid = f"M01@{i}"
        ms = dict(
            op="manuscript", id=mid, author="author", source=kind + "/main.tex", pdf=kind + "/main.pdf"
        )
        pre = dict(
            ms,
            op="preflight",
            log=kind + "/main.log",
            mapping=kind + "/claims.json",
            visual=f.report("visual-" + kind),
            editor="editor",
            edits=kind + "/edits.md",
            policy_check=dict(file=kind + "/recheck.md", date=harness.stamp()[:10], venue=kind),
        )
        p.put(pre["edits"])
        if journal:
            pre["title_page"] = "journal/title.md"
            p.put(pre["title_page"])
        if not journal:
            compile_paper(p.root, kind, True)
            with p.assertRaisesRegex(ValueError, "超页"):
                p.commit(pre)
        compile_paper(p.root, kind, False)
        p.commit(pre)
        p.rev = harness.execute(p.base, p.name, "apply", p.rev, [ms], with_plan=True)["rev"]
        for role in f.REFEREES:
            p.commit(
                dict(op="review", role=role, report=f.report(kind + "-" + role), cleared=True, id=mid)
            )
        if not journal:
            (p.root / "disclosure.md").write_text("AI disclosure: synthetic writing assistance.")
        p.reject(
            dict(
                op="finish",
                id=mid,
                policy_date=harness.stamp()[:10],
                checks=dict.fromkeys(f.FINAL, True),
                report=f.report(kind + "-audit"),
            )
        )
        p.commit(
            dict(
                op="finish",
                policy_date=harness.stamp()[:10],
                ai_record=dict(uses=["writing"], locator="AI disclosure", venue=kind, manuscript=mid),
                id=mid,
                checks=dict.fromkeys(f.FINAL, True),
                report=f.report(kind + "-audit"),
            )
        )
        if journal:
            from unittest.mock import patch

            tomorrow = "2099-01-03T00:00:00+00:00"
            with patch("harness.stamp", return_value=tomorrow):
                p.assertEqual(harness.plan(p.base, p.name)["stage"], "policy_refresh")
                with p.assertRaises(ValueError):
                    harness.package(p.base, p.name, p.base / "stale")
                p.commit(
                    dict(
                        op="policy_refresh",
                        id=mid,
                        venue=kind,
                        date=tomorrow[:10],
                        report=f.report("refresh"),
                    )
                )
                p.assertEqual(harness.plan(p.base, p.name)["stage"], "ready_for_human")
        exported = harness.package(p.base, p.name, p.base / kind)
        p.assertTrue(exported["ok"])
        subprocess.run(
            [
                sys.executable,
                "-B",
                str(f.ROOT / "tools/harness.py"),
                "verify-bundle",
                "--folder",
                str(p.base / kind),
                "--anonymous",
                exported["sha256"]["anonymous"],
                "--internal",
                exported["sha256"]["internal"],
            ],
            cwd=p.base,
            stdout=subprocess.PIPE,
            check=True,
        )
        with zipfile.ZipFile(p.base / kind / "anonymous.zip") as archive:
            p.assertEqual(
                set(archive.namelist()), {"paper.pdf"} if journal else {"main.tex", "paper.pdf"}
            )
        with zipfile.ZipFile(p.base / kind / "internal.zip") as archive:
            if journal:
                p.assertIn("journal/title.md", archive.namelist())
            else:
                summary = json.loads(archive.read("delivery.json"))["diagnostics"]
                p.assertEqual((summary["pages"], summary["counted_pages"]), (13, 12))
        p.assertTrue(p.read("verify")["ok"])


if __name__ == "__main__":
    project = f.Project()
    project.setUp()
    try:
        simulate(project)
        print("Conference overflow rejected, both synthetic packages verified")
    finally:
        project.doCleanups()
