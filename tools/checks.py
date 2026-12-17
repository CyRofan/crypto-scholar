"""Deterministic checks for research records. No network or model dependencies."""

import hashlib
import json
import math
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


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "JSON 对象出现重复键")
    return obj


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
    if file.suffix.lower() == ".json":
        json.loads(file.read_text(encoding="utf-8"), object_pairs_hook=unique)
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
        fields(
            t,
            "id title scores novelty risk test stop file",
            "doubt score excluded paths scope audit",
        )
        key = identifier(t["id"], "T")
        require(key not in seen, f"重复课题 {key}")
        seen.add(key)
        for f in ("title", "test", "stop", "file"):
            string(t[f], f)
        if "audit" in t:
            audit_info = t["audit"]
            fields(audit_info, "file context independent")
            require(audit_info["independent"] is True, "选题查新需要独立审查")
            string(audit_info["context"], "context")
            require(
                string(audit_info["file"], "file") != t["file"], "查新报告不能是选题档案本身"
            )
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
        require(
            not for_offer or n != "clear" or (complete and "audit" in t),
            "推荐 clear 课题需要 paths、scope 和独立 audit",
        )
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
    fields(report, "claim decision layers sources file", "paths scope context independent")
    identifier(report["claim"], "C")
    require(report["decision"] in ("clear", "covered", "partial", "unknown"), "无效查新判定")
    fields(report["layers"], " ".join(LAYERS))
    for key in LAYERS:
        string(report["layers"][key], key)
    for ref in strings(report["sources"], "sources", 1):
        identifier(ref, "S")
    string(report["file"], "file")
    if "context" in report or "independent" in report:
        require(report.get("independent") is True, "查新需要独立审查")
        string(report.get("context"), "context")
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


TOKEN = re.compile(r"\s*(?:(\d+(?:/[1-9]\d*)?)|([A-Za-z][A-Za-z0-9_]*)|([+*()^]))")


def _poly_add(a, b):
    out = dict(a)
    for mono, coeff in b.items():
        val = out.get(mono, Fraction(0)) + coeff
        if val:
            out[mono] = val
        else:
            out.pop(mono, None)
    return out


def _poly_mul(a, b):
    out = {}
    for m1, c1 in a.items():
        for m2, c2 in b.items():
            merged = dict(m1)
            for var, exp in m2:
                merged[var] = merged.get(var, 0) + exp
            mono = tuple(sorted(merged.items()))
            val = out.get(mono, Fraction(0)) + c1 * c2
            if val:
                out[mono] = val
            else:
                out.pop(mono, None)
    return out


def _poly_deficit(derived, goal):
    out = {}
    for mono, coeff in derived.items():
        diff = coeff - goal.get(mono, Fraction(0))
        if diff > 0:
            out[mono] = diff
    return out


def _poly_format(poly):
    if not poly:
        return "0"
    parts = []
    for mono, coeff in sorted(poly.items(), key=lambda kv: (-sum(e for _, e in kv[0]), kv[0])):
        vars_part = "*".join(v if e == 1 else f"{v}^{e}" for v, e in mono)
        if not vars_part:
            parts.append(str(coeff))
        elif coeff == 1:
            parts.append(vars_part)
        else:
            parts.append(f"{coeff}*{vars_part}")
    return " + ".join(parts)


def _parse_poly(value):
    if type(value) is int:
        require(value >= 0, "系数须为非负整数、分数或非负符号多项式")
        return {(): Fraction(value)} if value else {}
    require(isinstance(value, str) and value.strip(), "系数须为非负整数、分数或非负符号多项式")
    tokens = []
    pos = 0
    text = value.strip()
    while pos < len(text):
        match = TOKEN.match(text, pos)
        require(match is not None, f"非法系数表达式 {value}")
        pos = match.end()
        num, var, op = match.groups()
        if num is not None:
            tokens.append(("NUM", num))
        elif var is not None:
            tokens.append(("VAR", var))
        else:
            tokens.append(("OP", op))
    index = 0

    def peek():
        return tokens[index] if index < len(tokens) else (None, None)

    def parse_expr():
        acc = parse_term()
        while peek() == ("OP", "+"):
            nonlocal index
            index += 1
            acc = _poly_add(acc, parse_term())
        return acc

    def parse_term():
        acc = parse_factor()
        while peek() == ("OP", "*"):
            nonlocal index
            index += 1
            acc = _poly_mul(acc, parse_factor())
        return acc

    def parse_factor():
        nonlocal index
        kind, tok = peek()
        if (kind, tok) == ("OP", "("):
            index += 1
            inner = parse_expr()
            require(peek() == ("OP", ")"), f"括号未闭合 {value}")
            index += 1
            return inner
        if kind == "NUM":
            index += 1
            frac = Fraction(tok)
            return {(): frac} if frac else {}
        if kind == "VAR":
            index += 1
            exp = 1
            if peek() == ("OP", "^"):
                index += 1
                ekind, etok = peek()
                require(
                    ekind == "NUM" and "/" not in etok and int(etok) >= 1,
                    f"指数须为正整数 {value}",
                )
                exp = int(etok)
                index += 1
            return {((tok, exp),): Fraction(1)}
        raise ValueError(f"非法系数表达式 {value}")

    parsed = parse_expr()
    require(index == len(tokens), f"非法系数表达式 {value}")
    return parsed


def bound(request):
    """Compose nonnegative linear/DAG reductions with exact rational/polynomial coefficients."""
    require(isinstance(request, dict), "需要 JSON 对象")

    def terms(mapping):
        require(isinstance(mapping, dict), "terms、cost 和 goal 须为系数表")
        return {string(k, "term"): _parse_poly(v) for k, v in mapping.items()}

    costs = []
    if "steps" in request:
        fields(request, "root steps goal", "resources")
        root = string(request["root"], "root")
        rows = request["steps"]
        require(isinstance(rows, list) and rows, "steps 不能为空")
        rules = {}
        for row in rows:
            fields(row, "from terms", "cost")
            src = string(row["from"], "from")
            require(src not in rules, f"重复定义归约变量 {src}")
            rules[src] = terms(row["terms"])
            require(rules[src], f"归约步骤 {src} 缺少目标项")
            if "cost" in row:
                costs.append(terms(row["cost"]))
        require(root in rules, f"root 未出现在 steps 中 {root}")
        memo = {}
        visiting = set()

        def expand(var):
            if var in memo:
                return memo[var]
            require(var not in visiting, f"归约图存在循环 {var}")
            visiting.add(var)
            acc = {}
            for dst, coeff in rules[var].items():
                if dst in rules:
                    for leaf, sub in expand(dst).items():
                        acc[leaf] = _poly_add(acc.get(leaf, {}), _poly_mul(coeff, sub))
                else:
                    acc[dst] = _poly_add(acc.get(dst, {}), coeff)
            visiting.remove(var)
            memo[var] = acc
            return acc

        result = expand(root)
        require(set(memo) == set(rules), "存在与 root 断开的归约步骤")
        eliminated = set(rules)
    else:
        fields(request, "chain goal", "resources")
        chain = request["chain"]
        require(isinstance(chain, list) and chain, "chain 不能为空")
        result = {}
        factor = {(): Fraction(1)}
        seen = set()
        end = None
        for row in chain:
            fields(row, "from to scale terms", "cost")
            src, dst = string(row["from"], "from"), string(row["to"], "to")
            require(end is None or end == src, "相邻归约的资源表达或符号不匹配")
            seen.add(src)
            require(dst not in seen, "归约链循环")
            for key, value in terms(row["terms"]).items():
                result[key] = _poly_add(result.get(key, {}), _poly_mul(factor, value))
            factor = _poly_mul(factor, _parse_poly(row["scale"]))
            if "cost" in row:
                costs.append(terms(row["cost"]))
            end = dst
        require(not set(result).intersection(seen | {end}), "误差项与归约变量重名")
        result[end] = factor
        eliminated = seen

    goal = terms(request["goal"])
    require(not set(goal).intersection(eliminated), "目标不能引用待消去的中间变量")
    missing = {}
    for k, v in result.items():
        diff = _poly_deficit(v, goal.get(k, {}))
        if diff:
            missing[k] = _poly_format(diff)
    out = {
        "derived": {k: _poly_format(v) for k, v in result.items()},
        "deficit": missing,
        "implied_by_coefficients": not missing,
        "scope": "只比较给定归约上非负独立项（支持符号多项式）及可选资源预算的精确系数，定理适用性和新颖性仍需复核",
    }
    if "resources" in request:
        res = request["resources"]
        fields(res, "budget", "initial")
        total = terms(res.get("initial", {}))
        for row_cost in costs:
            for key, value in row_cost.items():
                total[key] = _poly_add(total.get(key, {}), value)
        budget = terms(res["budget"])
        res_missing = {}
        for k, v in total.items():
            diff = _poly_deficit(v, budget.get(k, {}))
            if diff:
                res_missing[k] = _poly_format(diff)
        out["resources"] = {
            "derived": {k: _poly_format(v) for k, v in total.items()},
            "deficit": res_missing,
            "within_budget": not res_missing,
        }
        out["implied_by_coefficients"] = not missing and not res_missing
    return out


def _is_prime(n):
    if n < 2:
        return False
    small = (2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37)
    for p in small:
        if n == p:
            return True
        if n % p == 0:
            return False
    d, s = n - 1, 0
    while d % 2 == 0:
        d //= 2
        s += 1
    for a in small:
        if a >= n:
            continue
        x = pow(a, d, n)
        if x in (1, n - 1):
            continue
        for _ in range(s - 1):
            x = pow(x, 2, n)
            if x == n - 1:
                break
        else:
            return False
    return True


def _pos_float(value, field):
    if type(value) is int:
        require(value > 0, f"{field} 须为正数")
        return float(value)
    if type(value) is float:
        require(math.isfinite(value) and value > 0, f"{field} 须为有限正数")
        return value
    if isinstance(value, str) and re.fullmatch(r"\d+(?:/[1-9]\d*)?", value.strip()):
        val = float(Fraction(value.strip()))
        require(val > 0, f"{field} 须为正数")
        return val
    raise ValueError(f"{field} 须为正整数、正浮点数或正分数字符串")


def _convolve_int(a, b):
    out = {}
    for k1, v1 in a.items():
        for k2, v2 in b.items():
            k = k1 + k2
            out[k] = out.get(k, 0) + v1 * v2
    return out


def _pow_pmf(weights, denom, copies):
    res_w, res_d = {0: 1}, 1
    base_w, base_d = dict(weights), denom
    exp = copies
    while exp > 0:
        if exp & 1:
            res_w = _convolve_int(res_w, base_w)
            res_d *= base_d
        exp >>= 1
        if exp:
            base_w = _convolve_int(base_w, base_w)
            base_d *= base_d
    return res_w, res_d


def _log2_ratio(num, den):
    if num <= 0:
        return None
    return round(math.log2(num) - math.log2(den), 4)


def lattice(request):
    """Deterministic checks for lattice parameters, Gaussian conventions, and exact discrete convolutions."""
    require(isinstance(request, dict), "需要 JSON 对象")
    mode = string(request.get("mode"), "mode")
    if mode == "ring_ntt":
        fields(request, "mode n q", "k m ntt bit_budget")
        n, q = request["n"], request["q"]
        require(type(n) is int and n >= 1, "n 须为正整数")
        require(type(q) is int and q >= 2, "q 须为 >= 2 的整数")
        power_of_two = (n & (n - 1)) == 0
        prime = _is_prime(q)
        issues = []
        if not power_of_two:
            issues.append(f"n={n} 不是 2 的幂")
        ntt_mode = request.get("ntt")
        ntt_ok = None
        if ntt_mode is not None:
            require(
                ntt_mode in ("negacyclic", "incomplete", "cyclic"),
                "ntt 须为 negacyclic、incomplete 或 cyclic",
            )
            if not prime:
                issues.append(f"q={q} 不是素数，不满足标准 NTT 素模条件")
            if ntt_mode == "negacyclic":
                ntt_ok = prime and power_of_two and (q - 1) % (2 * n) == 0
                if not ntt_ok:
                    issues.append(f"不满足完全负循环 NTT 条件 q ≡ 1 (mod {2 * n})，实际余数为 {q % (2 * n)}")
            else:
                ntt_ok = prime and power_of_two and (q - 1) % n == 0
                if not ntt_ok:
                    issues.append(f"不满足 NTT 条件 q ≡ 1 (mod {n})，实际余数为 {q % n}")
        out = {
            "mode": mode,
            "n": n,
            "q": q,
            "n_is_power_of_two": power_of_two,
            "q_is_prime": prime,
            "q_bits": (q - 1).bit_length(),
            "q_mod_n": q % n,
            "q_mod_2n": q % (2 * n),
            "ntt_ok": ntt_ok,
        }
        if "k" in request:
            k = request["k"]
            require(type(k) is int and k >= 1, "k 须为正整数")
            out["k"] = k
            out["effective_dim"] = n * k
        if "m" in request:
            m = request["m"]
            require(type(m) is int and m >= 1, "m 须为正整数")
            out["m"] = m
        if "bit_budget" in request:
            bb = request["bit_budget"]
            fields(bb, "pk_poly pk_bits", "ct_u_poly ct_u_bits ct_v_bits seed_bytes")
            for f in bb:
                require(type(bb[f]) is int and bb[f] >= 0, f"{f} 须为非负整数")
            pk_bits = bb["pk_poly"] * n * bb["pk_bits"]
            seed_bytes = bb.get("seed_bytes", 0)
            sizes = {"pk_bytes": (pk_bits + 7) // 8 + seed_bytes}
            if "ct_u_poly" in bb or "ct_u_bits" in bb or "ct_v_bits" in bb:
                ct_bits = (
                    bb.get("ct_u_poly", 0) * n * bb.get("ct_u_bits", 0) + n * bb.get("ct_v_bits", 0)
                )
                sizes["ct_bytes"] = (ct_bits + 7) // 8
            out["sizes"] = sizes
        out["ok"] = not issues
        out["issues"] = issues
        out["scope"] = "只校验环次数、模数素性、NTT 同余条件与序列化字节数，不替代安全比特估计"
        return out

    if mode == "gaussian":
        fields(
            request,
            "mode convention value",
            "compare_convention compare_value dimension tail_factor",
        )
        conv = string(request["convention"], "convention")
        require(conv in ("sigma", "s"), "convention 须为 sigma 或 s")
        val = _pos_float(request["value"], "value")
        root2pi = math.sqrt(2.0 * math.pi)
        sigma = val if conv == "sigma" else val / root2pi
        s_param = val * root2pi if conv == "sigma" else val
        issues = []
        out = {
            "mode": mode,
            "sigma": round(sigma, 8),
            "s": round(s_param, 8),
            "sqrt_2pi": round(root2pi, 8),
        }
        if "compare_convention" in request or "compare_value" in request:
            require(
                "compare_convention" in request and "compare_value" in request,
                "compare_convention 与 compare_value 须同时提供",
            )
            c_conv = string(request["compare_convention"], "compare_convention")
            require(c_conv in ("sigma", "s"), "compare_convention 须为 sigma 或 s")
            c_val = _pos_float(request["compare_value"], "compare_value")
            c_sigma = c_val if c_conv == "sigma" else c_val / root2pi
            ratio = sigma / c_sigma
            out["compare_ratio_sigma"] = round(ratio, 8)
            if abs(ratio - 1.0) > 1e-6:
                hint = ""
                if abs(ratio - root2pi) / root2pi < 1e-3 or abs(ratio - 1.0 / root2pi) * root2pi < 1e-3:
                    hint = "（疑似混淆 σ 与 s = √(2π)·σ 口径）"
                issues.append(f"两个高斯参数按统一 σ 口径不一致，比值为 {ratio:.6f}{hint}")
        if "dimension" in request or "tail_factor" in request:
            require(
                "dimension" in request and "tail_factor" in request,
                "dimension 与 tail_factor 须同时提供",
            )
            dim = request["dimension"]
            require(type(dim) is int and dim >= 1, "dimension 须为正整数")
            t = _pos_float(request["tail_factor"], "tail_factor")
            require(t > 1.0, "Banaszczyk 尾界要求 tail_factor > 1")
            log2_bound = dim * (math.log2(t) + (1.0 - t * t) / (2.0 * math.log(2.0)))
            out["banaszczyk"] = {
                "dimension": dim,
                "tail_factor": t,
                "norm_radius": round(t * sigma * math.sqrt(dim), 8),
                "log2_tail_upper_bound": round(log2_bound, 4),
            }
        out["ok"] = not issues
        out["issues"] = issues
        out["scope"] = "只核对 σ 与 s = √(2π)·σ 口径换算及 Banaszczyk 欧氏范数尾界，平滑参数与截断误差仍需另证"
        return out

    if mode == "convolution":
        fields(request, "mode distribution copies", "threshold union_count")
        copies = request["copies"]
        require(type(copies) is int and 1 <= copies <= 2048, "copies 须为 1–2048 的整数")
        dist = request["distribution"]
        require(isinstance(dist, dict), "distribution 须为对象")
        dtype = string(dist.get("type"), "distribution.type")
        if dtype == "cbd":
            fields(dist, "type eta")
            eta = dist["eta"]
            require(type(eta) is int and 1 <= eta <= 32, "eta 须为 1–32 的整数")
            base_w = {i - eta: math.comb(2 * eta, i) for i in range(2 * eta + 1)}
            base_d = 1 << (2 * eta)
        elif dtype == "uniform":
            fields(dist, "type low high")
            low, high = dist["low"], dist["high"]
            require(
                type(low) is int and type(high) is int and low <= high and high - low <= 1024,
                "uniform 区间须为合法整数且宽度 <= 1024",
            )
            base_w = {v: 1 for v in range(low, high + 1)}
            base_d = high - low + 1
        elif dtype == "pmf":
            fields(dist, "type weights")
            raw = dist["weights"]
            require(isinstance(raw, dict) and raw and len(raw) <= 257, "pmf weights 非法")
            fracs = {}
            total = Fraction(0)
            for k, v in raw.items():
                require(re.fullmatch(r"-?\d+", str(k)), f"pmf 支集键须为整数 {k}")
                if type(v) is int:
                    f = Fraction(v)
                elif isinstance(v, str) and re.fullmatch(r"\d+(?:/[1-9]\d*)?", v.strip()):
                    f = Fraction(v.strip())
                else:
                    raise ValueError(f"pmf 概率须为非负整数或分数字符串 {v}")
                require(f >= 0, "pmf 概率不能为负")
                total += f
                if f > 0:
                    fracs[int(k)] = f
            require(total == 1, f"pmf 概率之和须为 1，实际为 {total}")
            lcm_d = 1
            for f in fracs.values():
                lcm_d = math.lcm(lcm_d, f.denominator)
            base_w = {k: int(f * lcm_d) for k, f in fracs.items()}
            base_d = lcm_d
        else:
            raise ValueError(f"未知分布类型 {dtype}")

        weights, denom = _pow_pmf(base_w, base_d, copies)
        mean_num = sum(k * w for k, w in weights.items())
        mean = Fraction(mean_num, denom)
        second_num = sum(k * k * w for k, w in weights.items())
        var = Fraction(second_num, denom) - mean * mean
        out = {
            "mode": mode,
            "copies": copies,
            "support_range": [min(weights), max(weights)],
            "mean": str(mean),
            "variance": str(var),
            "ok": True,
            "issues": [],
            "scope": "仅对给定的独立同分布有限离散模型作精确卷积与尾概率计算，相关性与方案映射仍需数学证明",
        }
        if "threshold" in request:
            thr = request["threshold"]
            require(type(thr) is int and thr >= 0, "threshold 须为非负整数")
            one_sided = sum(w for k, w in weights.items() if k >= thr)
            two_sided = sum(w for k, w in weights.items() if abs(k) >= thr)
            out["threshold"] = thr
            out["tail_ge_one_sided"] = {
                "exact": str(Fraction(one_sided, denom)),
                "log2": _log2_ratio(one_sided, denom),
            }
            out["tail_ge_two_sided"] = {
                "exact": str(Fraction(two_sided, denom)),
                "log2": _log2_ratio(two_sided, denom),
            }
            if "union_count" in request:
                uc = request["union_count"]
                require(type(uc) is int and uc >= 1, "union_count 须为正整数")
                union_num = min(denom, uc * two_sided)
                out["union_count"] = uc
                out["union_bound_two_sided"] = {
                    "exact": str(Fraction(union_num, denom)),
                    "log2": _log2_ratio(union_num, denom),
                }
                if two_sided == 0:
                    iid_log2 = None
                elif two_sided >= denom:
                    iid_log2 = 0.0
                else:
                    # Exact survival probability 1 - (1 - p)^uc computed safely via log1p.
                    p_float = two_sided / denom if denom.bit_length() < 1000 else 2.0 ** (
                        math.log2(two_sided) - math.log2(denom)
                    )
                    if p_float == 0.0:
                        iid_log2 = _log2_ratio(uc * two_sided, denom)
                    else:
                        iid_val = -math.expm1(uc * math.log1p(-p_float))
                        iid_log2 = round(math.log2(iid_val), 4) if iid_val > 0 else None
                out["iid_assumption_two_sided"] = {
                    "log2": iid_log2,
                    "warning": "仅当各坐标严格独立同分布时才可用 1-(1-p)^M，共享秘密或随机性时须改用并集界或另证独立性",
                }
        return out

    raise ValueError(f"未知 lattice 模式 {mode}，可选 ring_ntt、gaussian、convolution")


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
    forbidden_terms=(),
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

    all_raw = "\n".join(raw_texts.values())
    all_clean = "\n".join(clean_texts.values())

    # 1. Placeholders and leftover TODO markers.
    if re.search(r"〔[^〕\n]+〕", all_raw):
        issues.append("LaTeX 源码残留未填写的中文模板占位符〔...〕")
    if re.search(r"\\(?:todo|fixme)\b|\b(?:TODO|FIXME|XXX)\b", all_raw):
        issues.append("LaTeX 源码残留 TODO/FIXME/XXX 标记")

    # 2. Labels and cross-references.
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

    # 3. Citations and BibTeX entries.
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
    bib_keys = set()
    for bpath in discovered_bibs:
        evidence(root_resolved, bpath)
        checked.append(bpath)
        btext = (root_resolved / bpath).read_text(encoding="utf-8")
        bib_keys.update(re.findall(r"@\w+\s*\{\s*([^,\s]+)\s*,", btext))
    if cited and discovered_bibs:
        missing_cites = sorted(cited - bib_keys)
        if missing_cites:
            issues.append("存在未在 BibTeX 中定义的引用键: " + ", ".join(missing_cites))
        unused_bib = sorted(bib_keys - cited)
        if unused_bib:
            warnings.append(f"BibTeX 中有 {len(unused_bib)} 条未被正文明示引用的条目")
    elif cited and not discovered_bibs:
        warnings.append("正文包含 \\cite 引用但未提供或发现 .bib 文件，无法核对文献键")

    # 4. Anonymity and internal-leakage scan.
    for author_val in _extract_braced(all_clean, "author"):
        stripped = re.sub(r"\s+", " ", author_val).strip()
        if stripped and not re.fullmatch(
            r"(?:anonymous(?:\s+author(?:s)?)?|\\empty|\\relax)", stripped, re.IGNORECASE
        ):
            issues.append(f"疑似非匿名 \\author 字段: {stripped[:80]}")
    for cmd in ("thanks", "institute", "email"):
        vals = [v.strip() for v in _extract_braced(all_clean, cmd) if v.strip()]
        if vals:
            issues.append(f"正文包含可能泄露身份的 \\{cmd} 字段")
    leak_patterns = [
        (r"(?:/Users/|/home/|C:\\Users\\)", "源码包含本机绝对路径"),
        (r"\b(?:STATE\.md|\.harness\.json|runs/[A-Za-z0-9._-]+)", "源码包含内部 harness 路径或状态文件名"),
        (r"https?://(?:www\.)?(?:github|gitlab)\.com/[A-Za-z0-9_.-]+", "源码包含可能暴露作者身份的代码仓库链接"),
    ]
    for pat, msg in leak_patterns:
        if re.search(pat, all_clean):
            issues.append(msg)
    for term in forbidden_terms:
        t = string(term, "forbidden_term")
        if re.search(re.escape(t), all_clean, re.IGNORECASE):
            issues.append(f"源码命中禁用匿名词: {t}")

    # 5. PDF metadata scan (uncompressed Info dictionary).
    if pdf_path:
        evidence(root_resolved, pdf_path)
        checked.append(pdf_path)
        pdf_bytes = (root_resolved / pdf_path).read_bytes()
        pdf_latin = pdf_bytes.decode("latin-1", errors="ignore")
        for meta_key in ("Author", "Creator"):
            for m in re.finditer(rf"/{meta_key}\s*\(([^)]*)\)", pdf_latin):
                val = m.group(1).strip()
                if meta_key == "Author" and val and not re.fullmatch(r"anonymous", val, re.IGNORECASE):
                    issues.append(f"PDF 元数据 /Author 非空: {val[:80]}")
                for term in forbidden_terms:
                    if term.lower() in val.lower():
                        issues.append(f"PDF 元数据 /{meta_key} 命中禁用词: {term}")
        if "/ObjStm" in pdf_latin:
            warnings.append("PDF 包含压缩对象流 (/ObjStm)，静态扫描仅覆盖未压缩元数据字典")

    # 6. Optional LaTeX compilation log scan.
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
        overfull = len(re.findall(r"Overfull \\hbox", ltext))
        if overfull:
            warnings.append(f"编译日志包含 {overfull} 处 Overfull \\hbox 排版警告")

    # 7. Optional claims_map verification against labels and registered non-withdrawn nodes.
    if claims_map is not None:
        require(isinstance(claims_map, list) and claims_map, "claims_map 须为非空数组")
        for row in claims_map:
            fields(row, "node label")
            nid = identifier(row["node"], "SLXC")
            lbl = string(row["label"], "label")
            if lbl not in labels:
                issues.append(f"主张映射标签未在 LaTeX 源码中定义: {nid} -> {lbl}")
            if nodes is not None:
                node = nodes.get(nid)
                if not node:
                    issues.append(f"主张映射节点未在项目日志中登记: {nid}")
                elif node.get("withdrawn"):
                    issues.append(f"主张映射节点已被撤回: {nid}")

    return {
        "ok": not issues,
        "checked_files": checked,
        "issues": issues,
        "warnings": warnings,
        "summary": {
            "tex_files": len(seen_tex),
            "bib_files": len(discovered_bibs),
            "labels": len(labels),
            "refs": len(refs),
            "citations": len(cited),
            "bib_entries": len(bib_keys),
        },
        "scope": "静态扫描源码交叉引用、文献键、匿名泄露、明文 PDF 元数据与编译日志；不替代人工阅读 PDF 版面与数学正确性复核",
    }
