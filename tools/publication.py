"""Read-only diagnostics for manuscript inputs."""

import re
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from checks import _strip_tex_comments, audit_manuscript_files, evidence, require


def formal_probe(root, tool):
    commands = {
        "lean": ["lean", "Probe.lean"],
        "easycrypt": ["easycrypt", "--version"],
        "tamarin-prover": ["tamarin-prover", "--version"],
    }
    if not shutil.which(tool):
        return dict(ok=False, reason="未安装", alternative="换用有该工具的独立环境")
    (root / "Probe.lean").write_text("theorem probe : 1 = 1 := rfl\n")
    command = commands[tool]
    if (
        tool == "lean"
        and Path(shutil.which(tool)).parent.name == "bin"
        and Path(shutil.which(tool)).parent.parent.name == ".elan"
    ):
        installed = sorted((Path.home() / ".elan/toolchains").glob("*/bin/lean"))
        if not installed:
            return dict(ok=False, reason="仅发现 elan，缺少本地工具链")
        command = [str(installed[-1]), "Probe.lean"]
    try:
        run = subprocess.run(command, cwd=root, capture_output=True, timeout=35)
        return dict(
            ok=run.returncode == 0,
            scope="proof" if tool == "lean" else "version",
            diagnostic=(run.stderr or run.stdout).decode(errors="replace")[-240:],
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return dict(ok=False, reason=str(exc))


def doctor(formal=(), cache=None, require_references=False):
    probes = {}
    refs = Path("references")
    if refs.is_dir() and not refs.is_symlink():
        for file in refs.iterdir():
            if not file.is_symlink() and file.is_file() and not file.name.startswith("."):
                try:
                    with file.open("rb") as stream:
                        header = stream.read(5)
                        probes[file.name] = bool(header)
                    if file.suffix.lower() == ".pdf":
                        probes[file.name] = (
                            header == b"%PDF-"
                            and subprocess.run(
                                ["pdfinfo", str(file.resolve())], capture_output=True, timeout=10
                            ).returncode
                            == 0
                        )
                except (OSError, subprocess.TimeoutExpired):
                    probes[file.name] = False
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        formal_checks = {tool: formal_probe(root, tool) for tool in formal}
        cache_ok = False
        try:
            with tempfile.TemporaryFile(dir=cache or root) as probe:
                probe.write(b"probe")
                probe.seek(0)
                cache_ok = probe.read() == b"probe"
        except OSError:
            pass
        (root / "probe.tex").write_text(r"\documentclass{article}\begin{document}Probe\end{document}")
        commands = [
            ["tectonic", "--only-cached", "probe.tex"]
            if shutil.which("tectonic")
            else ["pdflatex", "-no-shell-escape", "-halt-on-error", "probe.tex"],
            ["pdfinfo", "probe.pdf"],
            ["pdftoppm", "-singlefile", "-png", "-scale-to", "128", "probe.pdf", "probe"],
        ]
        checks = {}
        for cmd in commands:
            try:
                run = subprocess.run(cmd, cwd=root, capture_output=True, timeout=45)
                checks[cmd[0]] = (
                    True
                    if not run.returncode
                    else run.stderr.decode(errors="replace")[-400:] or "failed"
                )
            except (OSError, subprocess.TimeoutExpired) as exc:
                checks[cmd[0]] = str(exc)
        return dict(
            ok=all(x is True for x in checks.values())
            and (root / "probe.png").is_file()
            and all(v["ok"] for v in formal_checks.values())
            and cache_ok
            and (not require_references or bool(probes) and all(probes.values())),
            cache_writable=cache_ok,
            formal_checks=formal_checks,
            alternatives={
                k: "检查本地 TeX 缓存，或使用 pdflatex"
                if k in ("pdflatex", "tectonic")
                else "安装 Poppler 后重验"
                for k, v in checks.items()
                if v is not True
            },
            checks=checks,
            temporary_writable=True,
            references=probes,
            formal_available=[
                cmd for cmd in ("lean", "easycrypt", "tamarin-prover") if shutil.which(cmd)
            ],
            scope="离线最小编译、PDF 解析与渲染、本地文献读取。按需实测 Lean 证明或其他工具的版本命令。",
        )


def structure(root, path, policy, stack=(), *, outline=None):
    require(path not in stack and len(stack) < 32, "分文件循环或过深")
    evidence(root, path)
    text = _strip_tex_comments((root / path).read_text(encoding="utf-8"))

    def expand(match):
        part = match[1].strip()
        if not part.endswith(".tex"):
            part += ".tex"
        return structure(root, (Path(path).parent / part).as_posix(), policy, stack + (path,))

    text = re.sub(r"\\(?:input|include)\s*\{([^{}]+)\}", expand, text)
    if stack:
        return text
    titles = re.findall(r"\\section\s*(?:\[[^]]*\])?\s*\{([^{}]*)\}", text)
    issues = []
    if not titles or titles[0] != policy.get("first_section", "Introduction"):
        issues.append("首节须为 Introduction")
    if re.search(r"\\(?:input|include)\b|\\section\s*\{[^}]*\\", text):
        issues.append("无法静态识别章节宏")
    if re.search(r"\\(?:renewcommand|def|let|providecommand)\s*\{?\\section\b|\\csname\s*section", text):
        issues.append("检测到自定义章节命令，须提供可解析的章节结构")
    if len(re.findall(r"\\section(?!\s*\*)\b", text)) != len(titles):
        issues.append("无法解析全部编号章节")
    if outline:
        expected = [s["title"] for s in outline["sections"] if s["required"]]
        order = iter(titles)
        if not all(title in order for title in expected):
            issues.append("正文缺少大纲必读章节或顺序不符")
    if not set(policy["sections"]) <= set(titles):
        issues.append("缺少目标必需章节")
    if not re.search(
        r"\\documentclass\s*(?:\[[^]]*\])?\s*\{" + re.escape(policy["class"]) + r"\}", text
    ):
        issues.append("文档类不匹配")
    if "abstract_words" in policy:
        abstracts = re.findall(r"\\begin\{abstract\}(.*?)\\end\{abstract\}", text, re.S)
        if len(abstracts) != 1 or not 0 < len(abstracts[0].split()) <= policy["abstract_words"]:
            issues.append("摘要缺失或超出字数限制")
    if policy.get("page_scope") == "body":
        markers = list(re.finditer(r"\\typeout\{CS-BODY-END=\\thepage\}", text))
        if len(markers) != 1 or not re.match(
            r"\s*\\(?:clearpage|newpage)\s*\\(?:bibliography|printbibliography|begin\{thebibliography\}|appendix)",
            text[markers[0].end() :],
        ):
            issues.append("正文末尾须标注分页并紧接文献或附录")
    if "options" in policy:
        match = re.search(r"\\documentclass\s*\[([^]]*)\]", text)
        options = [v.strip() for v in match[1].split(",")] if match else []
        if sorted(options) != sorted(policy["options"]):
            issues.append("文档类选项不匹配")
    return dict(ok=not issues, issues=issues, titles=titles, warnings=[x for x in titles if "?" in x])


def preflight(root, state, item, forbidden=()):
    policy = state["venue"]["policy"]
    layout = structure(root, item["source"], policy, outline=state.get("outline"))
    links = item.get("public_links", {})
    require(
        isinstance(links, dict) and all(isinstance(why, str) and why.strip() for why in links.values()),
        "公开链接须提供逐项归属依据",
    )
    evidence(root, item["mapping"])
    result = audit_manuscript_files(
        root,
        item["source"],
        pdf_path=item["pdf"],
        log_path=item["log"],
        claims_map=json.loads((root / item["mapping"]).read_text()),
        nodes=state["nodes"],
        required_claims=state["writing"]["claims"],
        forbidden_terms=forbidden,
        anonymous=policy["anonymous"],
        public_links=links,
    )
    issues = result["issues"]
    issues.extend(layout["issues"])
    if state["venue"].get("profile") and policy["kind"] != "internal":
        intro = state["outline"]["sections"][0]
        if not set(state["writing"]["claims"]) <= set(intro["claims"]):
            issues.append("引言未映射全部核心贡献")
    log = (root / item["log"]).read_text(errors="replace")
    if "Output written on" not in log or "Overfull" in log:
        issues.append("日志缺少成功输出或存在排版溢出")
    try:
        info = subprocess.run(["pdfinfo", str(root / item["pdf"])], capture_output=True, timeout=30)
    except (subprocess.TimeoutExpired, OSError) as exc:
        raise ValueError("无法读取 PDF，请运行 doctor") from exc
    meta = info.stdout.decode(errors="replace")
    pages = re.search(r"(?m)^Pages:\s+(\d+)", meta)
    total = int(pages[1]) if pages else 0
    counted = total
    if policy.get("page_scope") == "body":
        boundaries = re.findall(r"(?m)^CS-BODY-END=(\d+)\s*$", log)
        counted = int(boundaries[0]) if len(boundaries) == 1 else 0
    result["summary"]["counted_pages"] = counted
    if info.returncode or not 0 < counted <= min(total, policy["pages"]):
        issues.append("PDF 不可读或超页")
    if policy["anonymous"] and re.search(r"(?im)^Author:[ \t]+(?![ \t]*anonymous\s*$)\S", meta):
        issues.append("PDF 作者信息未清除")
    result["summary"]["pages"] = int(pages[1]) if pages else None
    result["warnings"].extend(layout["warnings"])
    assets = []
    for path in result["checked_files"]:
        if not path.endswith(".tex"):
            continue
        source = _strip_tex_comments((root / path).read_text())
        for ref in re.findall(r"\\includegraphics\s*(?:\[[^]]*\])?\s*\{([^{}]+)\}", source):
            stem = Path(path).parent / ref
            choices = (
                [stem]
                if stem.suffix
                else [stem.with_suffix(s) for s in (".pdf", ".png", ".jpg", ".jpeg")]
            )
            found = [str(x) for x in choices if (root / x).is_file()]
            require(
                len(found) == 1 and Path(found[0]).suffix.lower() in (".png", ".jpg", ".jpeg", ".pdf"),
                "图形文件缺失或引用不唯一",
            )
            evidence(root, found[0])
            assets.append(found[0])
        for name in re.findall(
            r"\\(?:documentclass|usepackage)\s*(?:\[[^]]*\])?\s*\{([^{}]+)\}", source
        ):
            for token in name.split(","):
                for ext in (".cls", ".sty"):
                    candidate = Path(path).parent / (token.strip() + ext)
                    if (root / candidate).is_file():
                        evidence(root, str(candidate))
                        assets.append(str(candidate))
    profile = state["venue"].get("profile")
    if profile:
        approved = profile["template_files"]
        for name, expected in approved.items():
            path = str(Path(item["source"]).parent / name)
            require(evidence(root, path) == expected, "锁定模板摘要不匹配")
            assets.append(path)
        for path in assets:
            if path.endswith((".cls", ".sty", ".bst")):
                require(
                    Path(path).name in approved and evidence(root, path) == approved[Path(path).name],
                    "未获核准的本地模板",
                )
    result["checked_files"] = list(dict.fromkeys(result["checked_files"] + assets))
    for path in result["checked_files"]:
        if path.endswith((".tex", ".bib", ".cls", ".sty")):
            text = (root / path).read_text()
            if re.search(
                r"-----BEGIN (?:[A-Z ]+ )?PRIVATE KEY-----|(?:/Users/|/home/|\.harness\.json)", text
            ):
                issues.append("源码或文献包含私钥或内部路径")
    result["ok"] = not issues
    return result
