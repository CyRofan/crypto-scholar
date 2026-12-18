"""Read-only diagnostics for manuscript inputs."""

import re
from crypto_checks.semantic_diff import classify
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
        attempts, checks = {}, {}

        def probe_command(cmd):
            try:
                run = subprocess.run(cmd, cwd=root, capture_output=True, timeout=45)
                return True if not run.returncode else (run.stderr or run.stdout).decode(errors="replace")[-400:] or "failed"
            except (OSError, subprocess.TimeoutExpired) as exc:
                return str(exc)

        engines = [["tectonic", "--only-cached", "probe.tex"],
                   ["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "-halt-on-error", "probe.tex"]]
        for cmd in engines:
            if not shutil.which(cmd[0]):
                continue
            if cmd[0] == "pdflatex" and "miktex" in shutil.which("pdflatex").lower():
                cmd.insert(1, "--disable-installer")
            attempts[cmd[0]] = probe_command(cmd)
            if attempts[cmd[0]] is True and (root/"probe.pdf").is_file():
                checks[cmd[0]] = True
                break
        if checks:
            checks["pdfinfo"] = probe_command(["pdfinfo", "probe.pdf"])
            checks["pdftoppm"] = probe_command(["pdftoppm", "-singlefile", "-png", "-scale-to", "128", "probe.pdf", "probe"])
        else:
            checks["compiler"] = "未生成 PDF，跳过解析与渲染"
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
                if k in ("pdflatex", "tectonic", "compiler")
                else "安装 Poppler 后重验"
                for k, v in checks.items()
                if v is not True
            },
            checks=checks,
            compiler_attempts=attempts,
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


def select_visual_pages(tex, total, aux="", log="", limit=6):
    from crypto_checks.visual_pages import visual_plan
    return visual_plan({"main.tex": tex}, total, aux, log, limit)["visual_priority_pages"]


def visual_diagnostics(root, item, files, total, log, cache=None):
    from crypto_checks.visual_pages import read_sync, visual_plan
    source = root / item["source"]
    paths = {name:root / name for name in files if name.endswith(".tex")}
    tex = {name:_strip_tex_comments(path.read_text(encoding="utf8")) for name,path in paths.items()}
    aux = source.with_suffix(".aux")
    sync = source.with_suffix(".synctex.gz")
    newest = max(path.stat().st_mtime_ns for path in paths.values())
    content = ""
    if aux.is_file() and aux.resolve() == aux and aux.stat().st_mtime_ns >= newest:
        content = aux.read_text(encoding="utf8", errors="replace")
    use_sync = sync.is_file() and sync.resolve() == sync and sync.stat().st_mtime_ns >= newest
    limit = item.get("visual_limit", 6)

    def locate():
        locations = read_sync(sync, paths, total) if use_sync else {}
        return visual_plan(tex, total, content, log, limit, locations)

    if not cache:
        return locate()
    from checks import digest
    return cache.get("visual-pages", [str(source), list(tex.items()), total, content, log, limit,
                                      digest(sync) if use_sync else None], locate)


def trace_claims(root, state, item, claims):
    from checks import audit_claims
    from storage import parse
    evidence(root, item["mapping"])
    rows = parse((root / item["mapping"]).read_text(encoding="utf8"))
    result = audit_claims(_expand_tex(root, item["source"]), rows, state, claims)
    from crypto_checks.experiment_audit import audit_experiment
    for row in rows:
        exp = state["nodes"].get(row["node"], {}).get("experiment", {})
        if "measurement" in exp:
            summary = audit_experiment(root, exp)
            if row["baseline"] != summary["baseline"] or row["source_field"] not in summary["aggregates"]:
                result["issues"].append(f"{row['node']}: 表格基线或输出字段不符")
                result["ok"] = False
    missing = set(item.get("supplementary_evidence", [])) - {row["node"] for row in rows}
    if missing:
        result["issues"].append(f"缺补充实验映射 {sorted(missing)}")
        result["ok"] = False
    return result


def preflight(root, state, item, forbidden=(), *, strict=False, cache=None):
    policy = state["venue"]["policy"]
    def inspect_layout():
        return structure(root, item["source"], policy, outline=state.get("outline"))

    layout = cache.get("structure", [_expand_tex(root, item["source"]), policy, state.get("outline")],
                       inspect_layout) if cache else inspect_layout()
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
        cache=cache,
    )
    issues = result["issues"]
    if strict or item.get("diagnostics", {}).get("claim_trace_version") == 1:
        trace = trace_claims(root, state, item, state["writing"]["claims"])
        issues.extend(trace["issues"])
        result["warnings"].extend(trace["warnings"])
        result["summary"]["claim_trace_version"] = 1
    issues.extend(layout["issues"])
    if state["venue"].get("profile") and policy["kind"] != "internal":
        intro = state["outline"]["sections"][0]
        if not set(state["writing"]["claims"]) <= set(intro["claims"]):
            issues.append("引言未映射全部核心贡献")
    log = (root / item["log"]).read_text(errors="replace")
    if "Output written on" not in log:
        issues.append("日志缺少成功输出")
    def pdf_metadata():
        try:
            info = subprocess.run(["pdfinfo", str(root / item["pdf"])], capture_output=True, timeout=30)
        except (subprocess.TimeoutExpired, OSError) as exc:
            raise ValueError("无法读取 PDF，请运行 doctor") from exc
        require(info.returncode == 0, "PDF 不可读")
        output = info.stdout.decode(errors="replace")
        return "\n".join(line for line in output.splitlines() if line.startswith(("Author:", "Pages:")))

    exe = shutil.which("pdfinfo") if cache else None
    if exe:
        from checks import digest
        meta = cache.get("pdfinfo", [digest(Path(exe)), evidence(root, item["pdf"])], pdf_metadata)
    else:
        meta = pdf_metadata()
    pages = re.search(r"(?m)^Pages:\s+(\d+)", meta)
    total = int(pages[1]) if pages else 0
    counted = total
    if policy.get("page_scope") == "body":
        boundaries = re.findall(r"(?m)^CS-BODY-END=(\d+)\s*$", log)
        counted = int(boundaries[0]) if len(boundaries) == 1 else 0
    result["summary"]["counted_pages"] = counted
    result["summary"]["pdf_author_clear"] = not bool(re.search(
        r"(?im)^Author:[ \t]+(?![ \t]*anonymous\s*$)\S", meta))
    if not 0 < counted <= min(total, policy["pages"]):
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
            found = [x.as_posix() for x in choices if (root / x).is_file()]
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
                        evidence(root, candidate.as_posix())
                        assets.append(candidate.as_posix())
    if strict or item.get("diagnostics", {}).get("template_audit") == 1:
        from crypto_checks.venue_library import template_check
        expanded = _expand_tex(root, item["source"])
        review = template_check(root, item["source"], state["venue"], expanded, cache=cache)
        issues.extend(review["issues"])
        result["warnings"].extend(review["warnings"])
        assets.extend(review["files"])
        result["summary"]["template_audit"] = 1
        from crypto_checks.table_generation import generate
        generated = generate(root, state, item["mapping"], source=item["source"],
                             checked=result["checked_files"], text=expanded)
        issues.extend(generated["issues"])
        result["summary"]["generated_files"] = generated["files"]
    profile = state["venue"].get("profile")
    if profile:
        approved = profile["template_files"]
        for name, expected in approved.items():
            path = (Path(item["source"]).parent / name).as_posix()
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
    if "diagnostics" not in item and ("visual_limit" in item or item.get("op") == "preflight"):
        plan = visual_diagnostics(root, item, result["checked_files"], total, log, cache)
        result.update(plan, visual_model_tier="fast", pdf_sha256=evidence(root, item["pdf"]))
    elif "visual_report" in item.get("diagnostics", {}):
        from crypto_checks.visual_pages import report_pages
        meta = item["diagnostics"]
        report = item["visual"]["file"]
        evidence(root, report)
        sha = evidence(root, item["pdf"])
        require(sha == meta["pdf_sha256"] and total == meta["pages"], "视觉审稿 PDF 或页数变化")
        require(report_pages((root / report).read_text(encoding="utf-8-sig"), sha,
                             meta["visual_priority_pages"], total) == meta["checked_pages"], "实查页记录变化")
    if cache:
        result["cache"] = cache.stats()
    result["summary"]["warning_count"] = len(result["warnings"])
    result["ok"] = not issues
    return result


_TECH_ENVS = (
    "theorem",
    "lemma",
    "proposition",
    "corollary",
    "claim",
    "definition",
    "conjecture",
    "assumption",
    "proof",
    "algorithm",
    "algorithmic",
    "equation",
    "equation*",
    "align",
    "align*",
    "gather",
    "gather*",
    "multline",
    "multline*",
    "tabular",
)


def _expand_tex(root, path, stack=()):
    require(path not in stack and len(stack) < 32, "分文件循环或过深")
    evidence(root, path)
    text = _strip_tex_comments((root / path).read_text(encoding="utf-8"))

    def repl(match):
        part = match[1].strip()
        if not part.endswith(".tex"):
            part += ".tex"
        return _expand_tex(root, (Path(path).parent / part).as_posix(), stack + (path,))

    return re.sub(r"\\(?:input|include)\s*\{([^{}]+)\}", repl, text)


def _norm_ws(text):
    return re.sub(r"\s+", " ", text).strip()


def _technical_signature(text):
    """Extract conservative fingerprint of all math, technical environments, labels, and citations."""
    from checks import _extract_braced

    envs = []
    for env in _TECH_ENVS:
        pat = re.compile(
            r"\\begin\{" + re.escape(env) + r"\}(.*?)\\end\{" + re.escape(env) + r"\}",
            re.S,
        )
        envs.append((env, [_norm_ws(m) for m in pat.findall(text)]))
    # All display and inline math fragments.
    display_brackets = [_norm_ws(m) for m in re.findall(r"\\\[(.*?)\\\]", text, re.S)]
    display_dollars = [_norm_ws(m) for m in re.findall(r"\$\$(.*?)\$\$", text, re.S)]
    stripped_display = re.sub(r"\$\$.*?\$\$", " ", text, flags=re.S)
    inline_dollars = [_norm_ws(m) for m in re.findall(r"(?<!\\)\$([^$\n]+?)(?<!\\)\$", stripped_display)]
    inline_parens = [_norm_ws(m) for m in re.findall(r"\\\((.*?)\\\)", text, re.S)]
    cites = []
    for cmd in ("cite", "citet", "citep", "autocite", "parencite", "textcite", "nocite"):
        cites.extend(_norm_ws(x) for x in _extract_braced(text, cmd))
    labels = sorted(_norm_ws(x) for x in _extract_braced(text, "label"))
    bibs = sorted(
        _norm_ws(x)
        for x in _extract_braced(text, "bibliography") + _extract_braced(text, "addbibresource")
    )
    return {
        "envs": envs,
        "display_brackets": display_brackets,
        "display_dollars": display_dollars,
        "inline_dollars": inline_dollars,
        "inline_parens": inline_parens,
        "cites": cites,
        "labels": labels,
        "bibs": bibs,
    }


def _section_map(text):
    parts = re.split(r"(\\section\s*(?:\[[^]]*\])?\s*\{[^{}]*\})", text)
    sections = {}
    title = "__preamble__"
    buf = []
    for chunk in parts:
        m = re.match(r"\\section\s*(?:\[[^]]*\])?\s*\{([^{}]*)\}", chunk)
        if m:
            sections[title] = _norm_ws("".join(buf))
            title = m.group(1).strip()
            buf = []
        else:
            buf.append(chunk)
    sections[title] = _norm_ws("".join(buf))
    return sections


def manuscript_diff(root, old_source, new_source, *, old_mapping=None, new_mapping=None, evidence_changed=False):
    """Deterministic diff between manuscript revisions to safely enable incremental re-review."""
    root_resolved = Path(root).resolve()
    old_text = _expand_tex(root_resolved, old_source)
    new_text = _expand_tex(root_resolved, new_source)
    old_sig = _technical_signature(old_text)
    new_sig = _technical_signature(new_text)

    changed_tech_keys = [k for k in old_sig if old_sig[k] != new_sig[k]]
    if old_mapping and new_mapping:
        old_map = json.loads((root_resolved / old_mapping).read_text(encoding="utf-8"))
        new_map = json.loads((root_resolved / new_mapping).read_text(encoding="utf-8"))
        if old_map != new_map:
            changed_tech_keys.append("claims_map")

    old_secs = _section_map(old_text)
    new_secs = _section_map(new_text)
    all_titles = list(dict.fromkeys([*old_secs, *new_secs]))
    changed_sections = [t for t in all_titles if old_secs.get(t) != new_secs.get(t)]

    import difflib
    delta = difflib.unified_diff(old_text.splitlines(), new_text.splitlines(), "previous", "current", n=1, lineterm="")
    excerpt = []
    length = 0
    for line in delta:
        if length + len(line) > 2000:
            excerpt.append(line[:2000-length] + " [truncated]")
            break
        excerpt.append(line)
        length += len(line) + 1
    category, reasons = classify(old_text, new_text, changed_tech_keys)
    if evidence_changed:
        category, reasons = "evidence_change", reasons + ["evidence_digest"]
    math_or_cite_changed = bool(changed_tech_keys)
    return {
        "category": category,
        "review_reasons": reasons,
        "old_source": old_source,
        "new_source": new_source,
        "math_or_cite_changed": math_or_cite_changed,
        "changed_technical_facets": changed_tech_keys,
        "changed_sections": changed_sections,
        "unified_diff": "\n".join(excerpt),
        "carry_over_eligible": ["correctness", "novelty"] if category in ("format_only", "prose_only") else [],
    }
