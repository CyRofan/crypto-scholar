"""Static audits for formal verification files (Lean/EasyCrypt/CryptoVerif/ProVerif/Tamarin) and LaTeX manuscripts."""

import re
from pathlib import Path

from .core import evidence, fields, identifier, require, string

FORMAL_EXTENSIONS = (".lean", ".ec", ".cv", ".ocv", ".pv", ".spthy")


def _strip_formal_comments(text, ext):
    """Strip language-specific comments and string literals so static scans avoid false positives."""
    out = []
    i, n = 0, len(text)
    if ext == ".lean":
        open_tok, close_tok, line_tok, nested = "/-", "-/", "--", True
    elif ext in (".ec", ".cv", ".ocv", ".pv"):
        open_tok, close_tok, line_tok, nested = "(*", "*)", None, True
    else:  # .spthy
        open_tok, close_tok, line_tok, nested = "/*", "*/", "//", False

    block_depth = 0
    in_str = False
    while i < n:
        ch = text[i]
        nxt = text[i : i + 2]
        if block_depth > 0:
            if nested and nxt == open_tok:
                block_depth += 1
                i += 2
            elif nxt == close_tok:
                block_depth -= 1
                i += 2
            else:
                if ch == "\n":
                    out.append("\n")
                i += 1
            continue
        if in_str:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == '"':
                in_str = False
            if ch == "\n":
                out.append("\n")
            i += 1
            continue
        if nxt == open_tok:
            block_depth = 1
            i += 2
        elif line_tok and nxt == line_tok:
            while i < n and text[i] != "\n":
                i += 1
        elif ch == '"':
            in_str = True
            out.append('""')
            i += 1
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def audit_formal_files(root, paths):
    """Static trust-base & placeholder scan for Lean 4, EasyCrypt, CryptoVerif, ProVerif, and Tamarin files."""
    require(isinstance(paths, (list, tuple)) and paths, "至少提供一个形式化证明文件路径")
    root_resolved = root.resolve()
    checked = []
    placeholders = []
    axioms = []
    warnings = []
    issues = []

    for rel in paths:
        evidence(root_resolved, rel)
        ext = Path(rel).suffix.lower()
        require(
            ext in FORMAL_EXTENSIONS,
            f"不支持的形式化文件扩展名 {rel}，支持 {', '.join(FORMAL_EXTENSIONS)}",
        )
        checked.append(rel)
        raw = (root_resolved / rel).read_text(encoding="utf-8", errors="replace")
        clean = _strip_formal_comments(raw, ext)
        for lineno, line in enumerate(clean.splitlines(), 1):
            if ext == ".lean":
                for tok in re.findall(r"\b(?:sorry|admit|unsafe|implemented_by)\b", line):
                    placeholders.append({"file": rel, "line": lineno, "token": tok})
                if re.search(r"\bnative_decide\b", line):
                    warnings.append(f"{rel}:{lineno} 使用 native_decide（依赖编译器与内核外求值可信基）")
                if re.search(r"\bpartial\s+def\b", line):
                    warnings.append(f"{rel}:{lineno} 使用 partial def（未证停机）")
                m_ax = re.match(r"^\s*(?:private\s+|local\s+)?axiom\s+([A-Za-z0-9_.']+)", line)
                if m_ax:
                    axioms.append({"file": rel, "line": lineno, "name": m_ax.group(1), "kind": "axiom"})
            elif ext == ".ec":
                for tok in re.findall(r"\b(?:admit|admitted)\b", line):
                    placeholders.append({"file": rel, "line": lineno, "token": tok})
                m_ax = re.match(r"^\s*axiom\s+([A-Za-z0-9_.']+)", line)
                if m_ax:
                    axioms.append({"file": rel, "line": lineno, "name": m_ax.group(1), "kind": "axiom"})
            else:
                for tok in re.findall(r"\b(?:sorry|admit|admitted|TODO|FIXME|TBD)\b", line):
                    placeholders.append({"file": rel, "line": lineno, "token": tok})
                m_ax = re.match(
                    r"^\s*(axiom|restriction|proba|assumption)\s+([A-Za-z0-9_.']+)", line
                )
                if m_ax:
                    axioms.append(
                        {"file": rel, "line": lineno, "name": m_ax.group(2), "kind": m_ax.group(1)}
                    )

    if placeholders:
        issues.append(f"形式化文件中检测到 {len(placeholders)} 处未完成占位或非安全逃逸标记")
    return {
        "ok": not issues,
        "checked_files": checked,
        "placeholders": placeholders,
        "axioms": axioms,
        "issues": issues,
        "warnings": warnings,
        "scope": "静态剥离注释后扫描形式化文件的未完成占位（sorry/admit/unsafe）与显式公理/限制列表；不替代实际执行 Lean/EasyCrypt/CryptoVerif/Tamarin 校验器及人工核对命题与论文量词一致性",
    }


def _strip_tex_comments(text):
    return "\n".join(re.sub(r"(?<!\\)((?:\\\\)*)%.*", r"\1", line) for line in text.splitlines())


def _extract_braced(text, command):
    results = []
    pattern = re.compile(rf"\\{command}\s*(?:\[[^\]]*\])?\s*\{{")
    for match in pattern.finditer(text):
        start = match.end()
        depth = 1
        pos = start
        while pos < len(text) and depth > 0:
            ch = text[pos]
            if ch == "\\" and pos + 1 < len(text):
                pos += 2
                continue
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
            pos += 1
        if depth == 0:
            results.append(text[start : pos - 1])
    return results


def audit_manuscript_files(
    root,
    tex_path,
    *,
    pdf_path=None,
    bib_paths=(),
    log_path=None,
    claims_map=None,
    nodes=None,
    required_claims=(),
    forbidden_terms=(),
    anonymous=True,
    public_links=(),
    cache=None,
):
    """Static checks for LaTeX citations/labels, anonymity leaks, PDF Info metadata, logs, and claim maps."""
    root_resolved = root.resolve()
    evidence(root_resolved, tex_path)
    checked = []
    raw_texts = {}
    clean_texts = {}
    queue = [tex_path]
    seen_tex = set()
    issues = []
    warnings = []

    while queue:
        rel = queue.pop(0)
        if rel in seen_tex:
            continue
        seen_tex.add(rel)
        evidence(root_resolved, rel)
        checked.append(rel)
        raw = (root_resolved / rel).read_text(encoding="utf-8")
        clean = _strip_tex_comments(raw)
        raw_texts[rel] = raw
        clean_texts[rel] = clean
        parent_dir = Path(rel).parent
        for inc in _extract_braced(clean, "input") + _extract_braced(clean, "include"):
            inc_clean = inc.strip()
            if not inc_clean:
                continue
            cand = inc_clean if inc_clean.endswith(".tex") else inc_clean + ".tex"
            rel_cand = (parent_dir / cand).as_posix() if not cand.startswith("/") else cand
            if (root_resolved / rel_cand).is_file():
                queue.append(rel_cand)

    from .writing_hygiene import de_ai_hygiene
    from .discourse_audit import discourse_audit
    def scan():
        return [discourse_audit(clean_texts), *de_ai_hygiene(clean_texts)]

    discourse, blocked, flagged = cache.get("prose", list(clean_texts.items()), scan) if cache else scan()
    warnings.extend(discourse)
    issues.extend(blocked)
    warnings.extend(flagged)
    all_raw = "\n".join(raw_texts.values())
    all_clean = "\n".join(clean_texts.values())

    if re.search(r"〔[^〕\n]+〕", all_raw):
        issues.append("LaTeX 源码残留未填写的中文模板占位符〔...〕")
    if re.search(
        r"\\(?:todo|fixme|TBD)\b|\b(?:TODO|FIXME|XXX|TBD)\b|\[citation needed\]",
        all_raw,
        re.IGNORECASE,
    ):
        issues.append("LaTeX 源码残留 TODO/FIXME/XXX/TBD 或 citation needed 标记")

    labels = set(_extract_braced(all_clean, "label"))
    refs = set()
    for cmd in ("ref", "eqref", "autoref", "cref", "Cref", "pageref"):
        for item in _extract_braced(all_clean, cmd):
            for key in item.split(","):
                k = key.strip()
                if k:
                    refs.add(k)
    missing_refs = sorted(refs - labels)
    if missing_refs:
        issues.append("存在未定义的内部交叉引用: " + ", ".join(missing_refs))

    cited = set()
    for cmd in ("cite", "citet", "citep", "autocite", "parencite", "textcite", "nocite"):
        for item in _extract_braced(all_clean, cmd):
            for key in item.split(","):
                k = key.strip()
                if k and k != "*":
                    cited.add(k)
    discovered_bibs = list(bib_paths)
    tex_dir = Path(tex_path).parent
    for bib_arg in _extract_braced(all_clean, "bibliography") + _extract_braced(
        all_clean, "addbibresource"
    ):
        for piece in bib_arg.split(","):
            piece = piece.strip()
            if not piece:
                continue
            cand = piece if piece.endswith(".bib") else piece + ".bib"
            rel_bib = (tex_dir / cand).as_posix()
            if (root_resolved / rel_bib).is_file() and rel_bib not in discovered_bibs:
                discovered_bibs.append(rel_bib)
    bib_keys = set(_extract_braced(all_clean, "bibitem"))
    for bpath in discovered_bibs:
        evidence(root_resolved, bpath)
        checked.append(bpath)
        btext = (root_resolved / bpath).read_text(encoding="utf-8")
        def keys():
            return re.findall(r"@\w+\s*\{\s*([^,\s]+)\s*,", btext)
        bib_keys.update(cache.get("bib-keys", btext, keys) if cache else keys())
    if cited and (discovered_bibs or bib_keys):
        missing_cites = sorted(cited - bib_keys)
        if missing_cites:
            issues.append("存在未在 BibTeX 中定义的引用键: " + ", ".join(missing_cites))
        unused_bib = sorted(bib_keys - cited)
        if unused_bib:
            warnings.append(f"BibTeX 中有 {len(unused_bib)} 条未被正文明示引用的条目")
    elif cited and not discovered_bibs:
        issues.append("正文包含 \\cite 引用但未提供或发现 .bib 文件，无法核对文献键")

    for author_val in _extract_braced(all_clean, "author"):
        stripped = re.sub(r"\s+", " ", author_val).strip()
        if anonymous and stripped and not re.fullmatch(
            r"(?:anonymous(?:\s+author(?:s)?)?|\\empty|\\relax)", stripped, re.IGNORECASE
        ):
            issues.append(f"疑似非匿名 \\author 字段: {stripped[:80]}")
    for cmd in ("thanks", "institute", "email"):
        vals = [v.strip() for v in _extract_braced(all_clean, cmd) if v.strip()]
        if anonymous and vals:
            issues.append(f"正文包含可能泄露身份的 \\{cmd} 字段")
    leak_patterns = [
        (r"(?:/Users/|/home/|C:\\Users\\)", "源码包含本机绝对路径"),
        (r"\b(?:STATE\.md|\.harness\.json|runs/[A-Za-z0-9._-]+)", "源码包含内部 harness 路径或状态文件名"),
        (r"https?://(?:www\.)?(?:github|gitlab)\.com/[A-Za-z0-9_.-]+", "源码包含可能暴露作者身份的代码仓库链接"),
    ]
    for pat, msg in leak_patterns:
        if "代码仓库" in msg:
            if not anonymous:
                continue
            links = re.findall(
                r"https?://(?:www\.)?(?:github|gitlab)\.com/[A-Za-z0-9_.-]+(?:/[^\s{}]*)?", all_raw
            )
            if all(link in public_links for link in links):
                continue
        if re.search(pat, all_raw):
            issues.append(msg)
    for term in forbidden_terms:
        t = string(term, "forbidden_term")
        if re.search(re.escape(t), all_clean, re.IGNORECASE):
            issues.append(f"源码命中禁用匿名词: {t}")

    if pdf_path:
        evidence(root_resolved, pdf_path)
        checked.append(pdf_path)
        pdf_bytes = (root_resolved / pdf_path).read_bytes()
        pdf_latin = pdf_bytes.decode("latin-1", errors="ignore")
        for meta_key in ("Author", "Creator"):
            for m in re.finditer(rf"/{meta_key}\s*\(([^)]*)\)", pdf_latin):
                val = m.group(1).strip()
                if anonymous and meta_key == "Author" and val and not re.fullmatch(r"anonymous", val, re.IGNORECASE):
                    issues.append(f"PDF 元数据 /Author 非空: {val[:80]}")
                for term in forbidden_terms:
                    if term.lower() in val.lower():
                        issues.append(f"PDF 元数据 /{meta_key} 命中禁用词: {term}")
        if "/ObjStm" in pdf_latin:
            warnings.append("PDF 包含压缩对象流 (/ObjStm)，静态扫描仅覆盖未压缩元数据字典")

    if log_path:
        evidence(root_resolved, log_path)
        checked.append(log_path)
        ltext = (root_resolved / log_path).read_text(encoding="utf-8", errors="replace")
        for pat, msg in (
            (r"Undefined control sequence", "编译日志存在 Undefined control sequence"),
            (r"! LaTeX Error:", "编译日志存在 LaTeX Error"),
            (r"! Emergency stop", "编译日志存在 Emergency stop"),
            (r"LaTeX Warning: Citation .* undefined", "编译日志存在未定义 Citation 警告"),
            (r"LaTeX Warning: Reference .* undefined", "编译日志存在未定义 Reference 警告"),
        ):
            if re.search(pat, ltext):
                issues.append(msg)
        for number, line in enumerate(ltext.splitlines(), 1):
            if re.search(r"Overfull\s+\\[hv]box", line):
                size = re.search(r"(\d+(?:\.\d+)?)pt", line)
                bucket = warnings if size and float(size[1]) <= 2 else issues
                bucket.append(f"{log_path}:{number}: {line.strip()} (阈值 2pt)")

    if claims_map is not None:
        require(isinstance(claims_map, list) and claims_map, "claims_map 须为非空数组")
        from .claim_trace import OPTIONAL
        mapped_nodes = set()
        for row in claims_map:
            fields(row, "node label", OPTIONAL)
            nid = identifier(row["node"], "SLXC")
            lbl = string(row["label"], "label")
            mapped_nodes.add(nid)
            if lbl not in labels:
                issues.append(f"主张映射标签未在 LaTeX 源码中定义: {nid} -> {lbl}")
            if nodes is not None:
                node = nodes.get(nid)
                if not node:
                    issues.append(f"主张映射节点未在项目日志中登记: {nid}")
                elif node.get("withdrawn"):
                    issues.append(f"主张映射节点已被撤回: {nid}")
        for req_cid in required_claims:
            if req_cid not in mapped_nodes:
                issues.append(f"稿件绑定的主主张未出现在主张映射表中: {req_cid}")

    return {
        "ok": not issues,
        "checked_files": checked,
        "issues": issues,
        "warnings": warnings,
        "summary": {
            "discourse_warnings": len(discourse),
            "tex_files": len(seen_tex),
            "bib_files": len(discovered_bibs),
            "labels": len(labels),
            "refs": len(refs),
            "citations": len(cited),
            "bib_entries": len(bib_keys),
        },
        "scope": "静态扫描源码交叉引用、文献键、匿名泄露、明文 PDF 元数据与编译日志；不替代人工阅读 PDF 版面与数学正确性复核",
    }
