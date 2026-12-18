"""Versioned evidence and LaTeX anchors. Does not infer truth from text."""
import re
from .core import fields, identifier, require, string, strings

OPTIONAL = "type statement_id evidence assumptions locations metric baseline unit source_field model applicability measurement macro precision"
ANCHOR = re.compile(r"\\(?:label|ref|cref|autoref|eqref)\s*\{([^{}]+)\}")
SECTION = re.compile(r"\\begin\{abstract\}|\\end\{abstract\}|\\section\*?\s*(?:\[[^]]*\])?\{([^{}]+)\}")
RESULT = re.compile(r"\\begin\{(theorem|lemma|proposition|corollary|claim|table)\*?\}(.*?)\\end\{\1\*?\}", re.S)


def audit_claims(tex, rows, state, required):
    issues, warnings, trace = [], [], {}
    nodes = state["nodes"]
    require(isinstance(rows, list) and rows, "缺主张映射")
    labels = re.findall(r"\\label\s*\{([^{}]+)\}", tex)
    positions = {}
    section, number = "preamble", 0
    for token in re.finditer(SECTION.pattern + "|" + ANCHOR.pattern, tex):
        if token[2]:
            positions.setdefault(token[2], set()).update((section, f"section-{number}"))
        elif token[1]:
            number += 1
            section = token[1].strip().casefold()
        else:
            section = "abstract" if token[0].startswith("\\begin") else "preamble"

    environments = {}
    for match in RESULT.finditer(tex):
        for label in re.findall(r"\\label\s*\{([^{}]+)\}", match[2]):
            environments[label] = match[1]
    mapped, experiments = set(), set()
    for row in rows:
        fields(row, "node label", OPTIONAL)
        key = identifier(row["node"], "CLXS")
        label = string(row["label"], "label")
        node = nodes.get(key)
        if not node or node.get("withdrawn") or labels.count(label) != 1:
            issues.append(f"{key}: 节点失效或标签缺失、重复 {label}")
            continue
        mapped.add(key)
        if key.startswith("S"):
            continue
        fields(row, "node label type statement_id evidence assumptions locations", "metric baseline unit source_field model applicability measurement macro precision")
        sid = string(row["statement_id"], "statement_id")
        require(sid not in trace, f"重复 statement_id {sid}")
        refs = set(strings(row["evidence"], "evidence"))
        assumptions = set(strings(row["assumptions"], "assumptions"))
        locations = strings(row["locations"], "locations", 1)
        if key.startswith("C") and key not in required:
            issues.append(f"{key}: 未锁定贡献")
        if key.startswith("X"):
            experiments.add(key)
            if row["type"] != "experiment" or not node.get("experiment") or not state.get("reruns", {}).get(key, {}).get("ok"):
                issues.append(f"{key}: 缺通过的实验复跑")
            exp = node.get("experiment", {})
            if "measurement" in exp:
                for field in ("metric", "unit", "measurement"):
                    if row.get(field) != exp[field]:
                        issues.append(f"{key}: 稿件 {field} 与实验不符")
            for field in ("metric", "baseline", "unit", "source_field"):
                string(row.get(field), field)
        elif row["type"] not in ("theorem", "lemma", "proposition", "corollary", "claim", "construction"):
            issues.append(f"{key}: 主张类型无效")
        if row["type"] not in ("experiment", "construction") and environments.get(label) != row["type"]:
            issues.append(f"{key}: {label} 与声明环境类型不符")
        deps = set(node.get("deps", []))
        expected = {key} if key.startswith("X") else deps
        if refs != expected:
            issues.append(f"{key}: 证据版本不匹配，预期 {sorted(expected)}")
        todo, seen = list(deps), {key}
        while todo:
            dep = todo.pop()
            if dep in seen:
                continue
            seen.add(dep)
            if dep not in nodes or nodes[dep].get("withdrawn"):
                issues.append(f"{key}: 证据失效 {dep}")
            else:
                todo.extend(nodes[dep].get("deps", []))
        missing = set(node.get("crypto_contract", {}).get("assumptions", [])) - assumptions
        if "model" in row or node.get("applicability"):
            if row.get("model") != node.get("crypto_contract", {}).get("model"):
                issues.append(f"{key}: 稿件模型与研究契约不符")
        if node.get("applicability") or "applicability" in row:
            from .assumption_registry import scope_conflicts, validate_scope
            require(node.get("applicability") and row.get("applicability"), f"{key}: 适用范围缺失")
            validate_scope(row["applicability"])
            issues.extend(scope_conflicts(row["applicability"], node["applicability"], key))
        if missing:
            issues.append(f"{key}: 遗漏假设 {sorted(missing)}")
        for location in locations:
            if location.casefold() not in positions.get(label, set()):
                issues.append(f"{key}: {location} 未定位标签或引用 {label}")
        trace[sid] = dict(node=key, label=label, evidence=sorted(refs), locations=locations, type=row["type"])
    for key in sorted(set(required) - mapped):
        issues.append(f"缺主张 {key}")
    for key in required:
        for dep in nodes.get(key, {}).get("deps", []):
            if dep.startswith("X") and dep not in experiments:
                issues.append(f"{key}: 缺实验映射 {dep}")
    for section_match in re.finditer(
        r"\\begin\{abstract\}(.*?)\\end\{abstract\}|\\section\*?\{(Introduction|Conclusions?)\}(.*?)(?=\\section|\\end\{document\}|\Z)",
        tex, re.I | re.S
    ):
        title = (section_match[2] or "abstract").casefold()
        body = section_match[1] or section_match[3] or ""
        for sentence in re.split(r"(?<=[.!?])\s+", body):
            if re.search(r"\bwe (?:prove|show|establish|achieve|improve|reduce)|\d+(?:\.\d+)?\\?%", sentence, re.I):
                links = set(ANCHOR.findall(sentence))
                if not any(v["label"] in links for v in trace.values()):
                    warnings.append(f"{title} 有未直接定位证据的陈述，须人工核对: {sentence[:90]}")
    for match in RESULT.finditer(tex):
        targets = set(re.findall(r"\\label\s*\{([^{}]+)\}", match[2]))
        is_table = match[1] == "table"
        if not any(v["label"] in targets and (v["type"] == "experiment") == is_table for v in trace.values()):
            line = tex.count("\n", 0, match.start()) + 1
            (warnings if is_table else issues).append(f"展开源码第 {line} 行 {match[1]} 缺证据映射")
    return dict(ok=not issues, issues=issues, warnings=warnings, trace=trace,
                scope="仅核对结构、版本和位置，独立复核自然语言、条件与数据含义")
