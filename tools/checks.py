"""Deterministic checks for research records. No network or model dependencies."""

import hashlib
import re
from fractions import Fraction
from pathlib import Path

WEIGHTS = (25, 20, 20, 15, 10, 10)
LAYERS = ("direct", "specialization", "transform", "composition", "residual")
REFEREES = ("correctness", "novelty", "fit")
FINAL = (
    "novelty",
    "policy",
    "disclosure",
    "anonymous",
    "compiled",
    "citations",
    "reproduction",
    "responses",
    "packages",
)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def string(value, field):
    require(
        isinstance(value, str) and value.strip() and value == value.strip(),
        f"{field} 须为非空字符串，首尾不留空格",
    )
    return value


def fields(obj, required, optional=""):
    require(isinstance(obj, dict), "需要 JSON 对象")
    missing = set(required.split()) - obj.keys()
    extra = obj.keys() - set((required + " " + optional).split())
    require(not missing and not extra, f"缺字段 {sorted(missing)}，多余字段 {sorted(extra)}")


def identifier(value, kinds):
    require(
        re.fullmatch(rf"[{kinds}]\d+@[1-9]\d*", string(value, "id")),
        f"需要版本号，例如 {kinds[0]}01@1",
    )
    return value


def strings(items, field, minimum=0, maximum=None):
    require(
        isinstance(items, list)
        and len(items) >= minimum
        and (maximum is None or len(items) <= maximum),
        f"{field} 列表长度不合法",
    )
    for item in items:
        string(item, field)
    require(len(set(items)) == len(items), f"{field} 不能重复")
    return items


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def evidence(root, name):
    path = Path(string(name, "file"))
    require(
        not path.is_absolute()
        and ".." not in path.parts
        and path.parts
        and not any(part.startswith(".") for part in path.parts)
        and path.as_posix() == name
        and name != "STATE.md",
        f"无效项目相对路径 {name}",
    )
    file = root / path
    require(
        file.resolve() == file and file.is_file() and file.stat().st_size,
        f"缺少非空普通证据文件或包含链接 {name}",
    )
    if file.suffix.lower() == ".pdf":
        with file.open("rb") as stream:
            require(stream.read(5) == b"%PDF-", f"PDF 文件头错误 {name}")
    if file.suffix.lower() == ".md":
        text = file.read_text(encoding="utf-8")
        require(
            text.strip() and not re.search("〔[^〕\\n]+〕", text), f"空白或尚未填写的模板 {name}"
        )
    return digest(file)


def check_paths(paths, decision, sources=None):
    """Check consistency of declared evidence, never infer a theorem from prose."""
    require(isinstance(paths, list) and paths, "至少记录一条实际检查过的覆盖路径")
    results = set()
    for path in paths:
        fields(path, "kind source locator mapping result", "gap bound")
        kind, outcome = path["kind"], path["result"]
        require(kind in LAYERS[:-1], "未知覆盖方式")
        require(outcome in ("full", "part", "blocked", "open"), "未知路径结论")
        string(path["locator"], "原文版本与定位")
        string(path["mapping"], "前提和结论映射")
        ref = identifier(path["source"], "S")
        if sources is not None:
            require(ref in sources, "路径引用未列入来源")
        if outcome == "full":
            require("gap" not in path, "完整覆盖不能有未解缺口")
        else:
            string(path.get("gap"), "剩余差异或未核实条件")
        if "bound" in path:
            computed = bound(path["bound"])
            require(
                outcome != "full" or computed["implied_by_coefficients"],
                f"给定链未推出全部目标，缺项 {computed['deficit']}",
            )
        results.add(outcome)
    # Rejecting one route never proves novelty. A separate scope review is mandatory.
    if "full" in results:
        allowed = {"covered"}
    elif "part" in results:
        allowed = {"partial", "unknown"} if "open" in results else {"partial"}
    elif "open" in results:
        allowed = {"unknown"}
    else:
        allowed = {"unknown", "clear"}
    require(decision in allowed, f"结论与覆盖路径冲突，允许 {sorted(allowed)}")


def check_search(record, decision, sources=None):
    if "paths" in record:
        check_paths(record["paths"], decision, sources)
    if "scope" in record:
        string(record["scope"], "独立检索范围及剩余贡献")
    return "paths" in record and "scope" in record


def rank(topics, *, for_offer=False):
    require(isinstance(topics, list) and topics, "需要候选题数组")
    seen = set()
    pool = []
    for t in topics:
        fields(t, "id title scores novelty risk test stop file", "doubt score excluded paths scope")
        key = identifier(t["id"], "T")
        require(key not in seen, f"重复课题 {key}")
        seen.add(key)
        for f in ("title", "test", "stop", "file"):
            string(t[f], f)
        scores = t["scores"]
        require(
            isinstance(scores, list)
            and len(scores) == 6
            and all(type(i) is int and 0 <= i <= 5 for i in scores),
            "需要六项 0–5 整数分",
        )
        require(type(t["risk"]) is bool, "risk 须为布尔值")
        n = t["novelty"]
        require(n in ("clear", "covered", "partial", "unknown"), "无效查新结论")
        complete = check_search(t, n)
        require(not for_offer or n != "clear" or complete, "推荐 clear 课题需要 paths 和 scope")
        if n == "unknown":
            string(t.get("doubt"), "doubt")
        else:
            require("doubt" not in t, "仅 unknown 可附未决疑点")
        reason = ""
        if n in ("covered", "partial"):
            reason = "已覆盖或须先分拆"
        elif t["risk"]:
            if scores[1] < 4:
                reason = "高风险题意义不足"
        elif n != "clear" or min(scores[1:4]) < 3:
            reason = "稳健题尚有查新疑点或未过门槛"
        pool.append(
            dict(t, score=sum(w * v for w, v in zip(WEIGHTS, scores)) // 5, excluded=reason)
        )
    pool.sort(
        key=lambda t: (
            t["risk"],
            -t["score"],
            -t["scores"][0],
            -t["scores"][2],
            -t["scores"][5],
            t["id"],
        )
    )
    slots = {False: 3, True: 1}
    for t in pool:
        if not t["excluded"]:
            if slots[t["risk"]]:
                slots[t["risk"]] -= 1
            else:
                t["excluded"] = "名额已满"
    return pool


def novelty(report, *, replay=False):
    fields(report, "claim decision layers sources file", "paths scope")
    identifier(report["claim"], "C")
    require(report["decision"] in ("clear", "covered", "partial", "unknown"), "无效查新判定")
    fields(report["layers"], " ".join(LAYERS))
    for key in LAYERS:
        string(report["layers"][key], key)
    for ref in strings(report["sources"], "sources", 1):
        identifier(ref, "S")
    string(report["file"], "file")
    complete = check_search(report, report["decision"], report["sources"])
    return {
        "structural_check": "完整" if complete else "缺少结构化覆盖路径或检索边界",
        "eligible": report["decision"] == "clear" and (complete or replay),
        "claim": report["claim"],
        "decision": report["decision"],
    }


def affected(nodes, seeds):
    result = set(seeds)
    # Dependencies must be registered first. Iterate to a fixed point even after JSON sorting.
    while True:
        downstream = {k for k, v in nodes.items() if result.intersection(v["deps"])}
        if downstream <= result:
            return result
        result.update(downstream)


def distinct(reports, excluded=()):
    contexts = [r["context"] for r in reports]
    require(
        len(contexts) == len(set(contexts)) and not set(contexts).intersection(excluded),
        "审查者上下文重复或与作者重合",
    )
    require(len({r["file"] for r in reports}) == len(reports), "不同审查须使用独立报告文件")


def bound(request):
    """Compose x_i <= scale_i*x_(i+1) + sum(coeff * e), all terms nonnegative."""
    fields(request, "chain goal")
    chain = request["chain"]
    require(isinstance(chain, list) and chain, "chain 不能为空")

    def number(value):
        require(
            type(value) in (str, int) and re.fullmatch(r"\d+(?:/[1-9]\d*)?", str(value)),
            "系数须为非负整数或分数字符串，如 1/3",
        )
        return Fraction(value)

    def terms(mapping):
        require(isinstance(mapping, dict), "terms 和 goal 须为系数表")
        return {string(k, "term"): number(v) for k, v in mapping.items()}

    result = {}
    factor = Fraction(1)
    seen = set()
    end = None
    for row in chain:
        fields(row, "from to scale terms")
        src, dst = string(row["from"], "from"), string(row["to"], "to")
        require(end is None or end == src, "相邻归约的资源表达或符号不匹配")
        seen.add(src)
        require(dst not in seen, "归约链循环")
        for key, value in terms(row["terms"]).items():
            result[key] = result.get(key, 0) + factor * value
        factor *= number(row["scale"])
        end = dst
    require(not set(result).intersection(seen | {end}), "误差项与归约变量重名")
    result[end] = factor
    goal = terms(request["goal"])
    require(not set(goal).intersection(seen), "目标不能引用待消去的中间变量")
    missing = {k: str(v - goal.get(k, 0)) for k, v in result.items() if v > goal.get(k, 0)}
    return {
        "derived": {k: str(v) for k, v in result.items()},
        "deficit": missing,
        "implied_by_coefficients": not missing,
        "scope": "只比较给定链上非负独立项的精确系数，资源映射、定理适用性和新颖性仍需复核",
    }
