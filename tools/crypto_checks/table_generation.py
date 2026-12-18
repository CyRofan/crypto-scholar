"""Render frozen experiment aggregates as stable, anonymous LaTeX source."""
import hashlib
import json
import re
from fractions import Fraction
from pathlib import Path

from .core import evidence, require, unique
from .experiment_audit import audit_experiment

MACROS = "results-macros.tex"
TABLES = "results-tables.tex"


def rounded(value, places):
    """Exact half-even rounding, including ties and negative zero."""
    require(type(places) is int and 0 <= places <= 3, "小数位须为 0–3")
    n = round(Fraction(value) * 10**places)
    digits = str(abs(n)).zfill(places+1)
    return ("-" if n < 0 else "") + (digits[:-places]+"."+digits[-places:] if places else digits)


def escape(value):
    require(isinstance(value, str) and value and value.isprintable(), "表格字段须为可打印文本")
    special = {"\\":r"\textbackslash{}", "^":r"\textasciicircum{}", "~":r"\textasciitilde{}",
               "µ":r"\ensuremath{\mu}", "μ":r"\ensuremath{\mu}"}
    return "".join(special.get(c, "\\"+c if c in "%$#&_{}" else c) for c in value)


def suffix(index):
    text = ""
    while index:
        index, remainder = divmod(index-1, 26)
        text = chr(65+remainder)+text
    return text


def render(root, state, rows):
    require(isinstance(rows, list), "映射须为数组")
    groups, macros, records, seen = {}, [], [], set()
    for row in rows:
        key = row["node"]
        if not key.startswith("X"):
            continue
        node = state["nodes"].get(key)
        require(node and not node.get("withdrawn"), f"实验失效 {key}")
        exp = node.get("experiment", {})
        if "measurement" not in exp:
            require("macro" not in row and "precision" not in row, "生成表格须有冻结比较协议")
            continue
        require(state.get("reruns", {}).get(key, {}).get("ok"), f"{key} 缺有效复跑")
        info = audit_experiment(root, exp)
        name = row["source_field"]
        require(name in info["aggregates"] and row["baseline"] == info["baseline"]
                and all(row.get(k) == exp[k] for k in ("unit", "metric", "measurement")),
                f"{key} 表格字段与冻结实验不一致")
        label = row["label"]
        require(re.fullmatch(r"[A-Za-z][A-Za-z0-9:_.-]*", label), "无效表格标签")
        prefix = row.get("macro", "Result"+suffix(len(records)+1))
        require(re.fullmatch("[A-Za-z]+", prefix) and prefix not in seen, "宏名前缀须为唯一英文字母串")
        seen.add(prefix)
        places = row.get("precision", 2)
        baseline = Fraction(info["aggregates"][row["baseline"]])
        value = Fraction(info["aggregates"][name])
        change = rounded(100*(value-baseline)/abs(baseline), places)+r"\%" if baseline else "N/A"
        values = dict(Baseline=rounded(baseline, places), Value=rounded(value, places), Change=change)
        for field, number in values.items():
            macros.append(r"\newcommand{\%s%s}{%s}" % (prefix, field, number))
        records.append(dict(node=key, macro=prefix, label=label, values=values,
                            output_sha256=evidence(root, exp["output"])))
        groups.setdefault(label, []).append(
            r"%s (%s) & %s & \%sBaseline & %s & \%sValue & \%sChange \\" %
            (escape(row["metric"]), escape(row["unit"]), escape(row["baseline"]), prefix,
             escape(name), prefix, prefix))
    if not records:
        return {}, []
    tables = []
    for label, lines in groups.items():
        tables.extend([r"\begin{table}[tb]", r"\centering",
                       r"\caption{Results and relative changes from the baseline.}",
                       r"\label{%s}" % label, r"\begin{tabular}{llrlrr}", r"\hline",
                       r"Metric & Baseline & Value & Variant & Value & Change \\", r"\hline",
                       *lines, r"\hline", r"\end{tabular}", r"\end{table}"])
    return {MACROS: ("\n".join(macros)+"\n").encode(), TABLES: ("\n".join(tables)+"\n").encode()}, records


def generate(root, state, mapping, *, write=False, checked=None, source=None, text=None):
    evidence(root, mapping)
    rows = json.loads((root / mapping).read_text(encoding="utf8"), object_pairs_hook=unique)
    files, records = render(root, state, rows)
    folder = Path(source or mapping).parent
    if files and text is not None:
        for row in records:
            prefix = row["macro"]
            for field in row["values"]:
                macro = prefix + field
                if len(re.findall(r"\\newcommand\s*\{\\" + macro + r"\}", text)) != 1 or re.search(
                    r"\\(?:renewcommand|providecommand|def|let)\s*\{?\\" + macro + r"\b", text
                ):
                    raise ValueError(f"数值宏重复定义或被覆盖 {macro}")
    errors, hashes, missing = [], {}, []
    for name, data in files.items():
        rel = (folder / name).as_posix()
        path = root / rel
        require(path.resolve() == path and path.is_relative_to(root), "不允许链接或项目外输出")
        hashes[rel] = hashlib.sha256(data).hexdigest()
        if checked is not None and rel not in checked:
            errors.append(f"主稿未引入 {rel}")
        if path.exists():
            if evidence(root, rel) != hashes[rel]:
                errors.append(f"{rel} 与冻结输出不一致，请在新版本目录生成")
        elif write:
            missing.append((path, data))
        else:
            errors.append(f"缺少自动生成文件 {rel}")
    if not errors:
        for path, data in missing:
            with path.open("xb") as stream:
                stream.write(data)
    return dict(ok=not errors, issues=errors, files=hashes, records=records)
