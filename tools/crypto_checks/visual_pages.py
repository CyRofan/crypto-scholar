"""Conservative physical page selection. TeX and sidecars are data only."""
import gzip
import os
import re
import zlib
from collections import defaultdict
from .core import require

ENVS = ("table|figure|longtable|tabularx?|algorithmic|algorithm|align(?:ed|at|edat)?|"
        "gather(?:ed)?|multline|split|equation|displaymath|eqnarray|cases|array|flalign")
RISK = re.compile(r"\\begin\{("+ENVS+r")(\*?)\}|\\\[|\$\$|\\(resizebox|scalebox|includegraphics)\b")
LABEL = re.compile(r"\\newlabel\{([^}]+)\}\{\{[^{}]*\}\{(\d+)\}")


def read_sync(path, sources, total):
    """Match only known source names. Never open paths from SyncTeX."""
    tags, pages, page = {}, defaultdict(set), None
    if not path.is_file() or path.resolve() != path:
        return {}
    try:
        with gzip.open(path, "rb") as stream:
            size = 0
            while True:
                line = stream.readline(65537)
                if not line:
                    break
                if len(line) > 65536:
                    return {}
                size += len(line)
                if size > 32*1024*1024:
                    return {}
                line = line.decode("utf8", errors="replace").strip()
                if line.startswith("Input:"):
                    _, tag, name = line.split(":", 2)
                    name = name.replace("\\", "/").replace("/./", "/")
                    # Lexical comparison only: SyncTeX may contain unrelated or remote paths.
                    resolved = os.path.normcase(os.path.normpath(path.parent / name))
                    choices = [src for src in sources if resolved == os.path.normcase(sources[src])]
                    if len(choices) == 1:
                        tags[tag] = choices[0]
                elif re.fullmatch(r"\{\d+", line):
                    page = int(line[1:])
                    if not 1 <= page <= total:
                        return {}
                elif line.startswith("}"):
                    page = None
                elif page:
                    match = re.match(r"[\[(vhxkg$r](\d+),(\d+)(?:,\d+)?:", line)
                    if match and match[1] in tags:
                        pages[tags[match[1]], int(match[2])].add(page)
    except (OSError, EOFError, ValueError, zlib.error):
        return {}
    return pages


def visual_plan(files, total, aux="", log="", limit=6, sync=None):
    require(type(limit) is int and limit > 0, "visual-limit 须为正整数")
    if total < 1:
        return dict(visual_priority_pages=[], visual_reasons={}, coverage="unavailable")
    sync = sync or {}
    labels, reasons = defaultdict(set), defaultdict(set)
    for name, number in LABEL.findall(aux):
        labels[name].add(int(number))
    reasons[1].add("title")
    reasons[total].add("last-page")
    unresolved = []
    for path, tex in files.items():
        covered_until = 0
        for m in RISK.finditer(tex):
            if m.start() < covered_until:
                continue
            env = m[1] or m[3] or "displaymath"
            end = (r"\end{"+env+m[2]+"}" if m[1] else
                   r"\]" if m[0] == r"\[" else "$$" if m[0] == "$$" else "\n")
            pos = tex.find(end, m.end())
            if pos < 0 and end != "\n":
                unresolved.append(f"{path}:unclosed-{env}")
                break
            if pos < 0:
                pos = len(tex)
            if end != "\n":
                covered_until = pos+len(end)
            start = tex.count("\n", 0, m.start()) + 1
            stop = start + tex.count("\n", m.start(), pos)
            region = tex[m.start():pos]
            located = {p for n in range(start, stop+1) for p in sync.get((path,n), ())}
            anchors = re.findall(r"\\label\s*\{([^{}]+)\}", region)
            if not located and env not in ("longtable", "algorithmic") and r"\allowdisplaybreaks" not in tex:
                if anchors and all(len(labels[k]) == 1 for k in anchors):
                    located = {p for k in anchors for p in labels[k]}
            if not located or not all(1 <= p <= total for p in located):
                unresolved.append(f"{path}:{start}:{env}")
                continue
            if env in ("longtable", "algorithmic") and stop > start:
                if len(located) == 1 and not (sync.get((path,start)) and sync.get((path,stop))):
                    unresolved.append(f"{path}:{start}:multi-page")
                located = range(min(located), max(located)+1)
            why = "wide-equation" if env.startswith(("align","gather","equation","display","split","multline","cases","array","flalign","eqnarray")) else env
            for page in located:
                reasons[page].add(why)
                if m[2]:
                    reasons[page].add("starred-environment")
                for cmd in ("resizebox","scalebox","includegraphics"):
                    if "\\"+cmd in region:
                        reasons[page].add(cmd)
    for marker in re.finditer(r"Overfull\s+\\[hv]box", log):
        match = re.search(r"\[(\d+)[\]{\s]", log[marker.end():])
        if match and 1 <= int(match[1]) <= total:
            reasons[int(match[1])].add("overfull")
        else:
            unresolved.append("unlocated-overfull")
    if unresolved:
        for page in range(1,total+1):
            reasons[page].add("full-fallback")
    else:
        for page in sorted(reasons):
            if len(reasons) >= limit:
                break
            if 1 < page < total:
                reasons[page+1].add("neighbor")
    return dict(visual_priority_pages=sorted(reasons),
                visual_reasons={str(n):sorted(reasons[n]) for n in sorted(reasons)},
                coverage="full" if len(reasons)==total else "risk-based", unlocated=unresolved)


def report_pages(text, digest, required, total):
    require(len(re.findall(r"(?m)^PDF-SHA256:", text)) == len(re.findall(r"(?m)^Pages:", text)) == 1,
            "视觉报告须有唯一 PDF-SHA256 和 Pages")
    hashes = re.findall(r"(?m)^PDF-SHA256:[ \t]*([a-f0-9]{64})[ \t]*$", text)
    lines = re.findall(r"(?m)^Pages:[ \t]*([\d, \t]+)$", text)
    require(hashes == [digest] and len(lines) == 1, "视觉报告须绑定本版 PDF-SHA256 和 Pages")
    pages = [int(x.strip()) for x in lines[0].split(",")]
    require(len(pages) == len(set(pages)) and all(1 <= n <= total for n in pages), "实查页重复或越界")
    require(set(required) <= set(pages), f"视觉报告漏检 {sorted(set(required)-set(pages))}")
    return sorted(pages)
