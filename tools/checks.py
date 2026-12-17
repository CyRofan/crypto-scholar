"""Deterministic checks for research records. No network or model dependencies."""

import hashlib
import json
import math
import re
from fractions import Fraction
from pathlib import Path

WEIGHTS = (25, 20, 20, 15, 10, 10)
LAYERS = ("direct", "specialization", "transform", "composition", "residual")
REFEREES = ("correctness", "novelty", "fit", "writing")
DOMAIN_PROFILES = (
    "lattice",
    "public-key",
    "symmetric",
    "zk",
    "mpc-protocols",
    "fhe-advanced",
    "implementation",
    "foundations",
    "custom",
)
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


def scope_spec(data):
    """Validate a project research-direction specification (broad domain and optional fine-grained focus)."""
    fields(data, "domain user", "focus profiles constraints checklists references")
    out = {
        "domain": string(data["domain"], "domain"),
        "user": string(data["user"], "user"),
    }
    if "references" in data:
        out["references"] = strings(data["references"], "references", 1)
        for key in out["references"]:
            identifier(key, "S")
    if "focus" in data:
        out["focus"] = string(data["focus"], "focus")
    if "profiles" in data:
        profs = strings(data["profiles"], "profiles", 1)
        for prof in profs:
            require(prof in DOMAIN_PROFILES, f"未知领域画像 {prof}，可选 {list(DOMAIN_PROFILES)}")
        out["profiles"] = profs
    if "constraints" in data:
        out["constraints"] = string(data["constraints"], "constraints")
    if "checklists" in data:
        out["checklists"] = strings(data["checklists"], "checklists", 1)
    return out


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


def _pos_int_expr(value, field, *, minimum=1, max_exp=4096):
    if type(value) is int:
        require(value >= minimum, f"{field} 须为 >= {minimum} 的整数")
        return value
    if isinstance(value, str):
        text = value.strip()
        match = re.fullmatch(r"2\^(\d+)", text)
        if match:
            exp = int(match.group(1))
            require(0 <= exp <= max_exp, f"{field} 的 2 的幂指数须在 0–{max_exp} 之间")
            val = 1 << exp
            require(val >= minimum, f"{field} 须为 >= {minimum} 的整数")
            return val
        if re.fullmatch(r"\d+", text):
            val = int(text)
            require(val >= minimum, f"{field} 须为 >= {minimum} 的整数")
            return val
    raise ValueError(f"{field} 须为正整数或 2^k 字符串")


def _two_adicity(n):
    if n <= 0:
        return 0
    k = 0
    while n % 2 == 0:
        n //= 2
        k += 1
    return k


def _parse_prob(value, field):
    if type(value) is int:
        require(0 <= value <= 1, f"{field} 概率须在 [0, 1] 内")
        return Fraction(value)
    if isinstance(value, str):
        text = value.strip()
        if "/" in text:
            parts = text.split("/", 1)
            num_s, den_s = parts[0].strip(), parts[1].strip()
            require(re.fullmatch(r"\d+", num_s) is not None, f"{field} 分子非法")
            num = int(num_s)
            den = _pos_int_expr(den_s, f"{field} 分母")
            frac = Fraction(num, den)
            require(0 <= frac <= 1, f"{field} 概率须在 [0, 1] 内")
            return frac
        if re.fullmatch(r"[01]", text):
            return Fraction(int(text))
    raise ValueError(f"{field} 须为 [0, 1] 内的整数或分数字符串（分母支持 2^k）")


def _format_prob(frac):
    out = {"log2": _log2_ratio(frac.numerator, frac.denominator)}
    if max(frac.numerator.bit_length(), frac.denominator.bit_length()) <= 512:
        out["exact"] = str(frac)
    else:
        out["exact"] = None
    return out


def crypto(request):
    """Deterministic checks for cross-domain crypto parameters: field/group, birthday/sponge, and soundness."""
    require(isinstance(request, dict), "需要 JSON 对象")
    mode = string(request.get("mode"), "mode")

    if mode == "field_group":
        fields(
            request,
            "mode modulus",
            "order cofactor group_size two_adicity target_bits require_prime",
        )
        modulus = _pos_int_expr(request["modulus"], "modulus", minimum=2)
        mod_prime = _is_prime(modulus)
        mod_2ad = _two_adicity(modulus - 1)
        issues = []
        if "require_prime" in request:
            require(type(request["require_prime"]) is bool, "require_prime 须为布尔值")
            if request["require_prime"] and not mod_prime:
                issues.append("modulus 不是素数")
        out = {
            "mode": mode,
            "modulus_bits": modulus.bit_length(),
            "modulus_is_prime": mod_prime,
            "modulus_two_adicity": mod_2ad,
        }
        order = None
        order_2ad = None
        if "order" in request:
            order = _pos_int_expr(request["order"], "order", minimum=2)
            ord_prime = _is_prime(order)
            order_2ad = _two_adicity(order - 1)
            dl_bits = round(0.5 * math.log2(order), 4)
            out.update(
                order_bits=order.bit_length(),
                order_is_prime=ord_prime,
                order_two_adicity=order_2ad,
                generic_dl_bits=dl_bits,
            )
            if not ord_prime:
                issues.append("子群阶 order 不是素数，需核查 Pohlig-Hellman 分解风险")
        if "group_size" in request:
            gsize = _pos_int_expr(request["group_size"], "group_size", minimum=2)
            out["group_size_bits"] = gsize.bit_length()
            if order is not None:
                if gsize % order != 0:
                    issues.append("group_size 不能被子群阶 order 整除")
                else:
                    derived_cof = gsize // order
                    out["derived_cofactor"] = derived_cof
                    if "cofactor" in request:
                        cof = _pos_int_expr(request["cofactor"], "cofactor", minimum=1)
                        out["cofactor"] = cof
                        if cof != derived_cof:
                            issues.append(f"order * cofactor 与 group_size 不符（实际余因子 {derived_cof}）")
        elif "cofactor" in request:
            require(order is not None, "提供 cofactor 须同时提供 order")
            cof = _pos_int_expr(request["cofactor"], "cofactor", minimum=1)
            out["cofactor"] = cof
            out["implied_group_size_bits"] = (order * cof).bit_length()
        if "two_adicity" in request:
            req_2ad = request["two_adicity"]
            require(type(req_2ad) is int and req_2ad >= 1, "two_adicity 须为正整数")
            checked_val = order_2ad if order is not None else mod_2ad
            checked_target = "order - 1" if order is not None else "modulus - 1"
            out["two_adicity_checked_on"] = checked_target
            out["two_adicity_ok"] = checked_val >= req_2ad
            if checked_val < req_2ad:
                issues.append(
                    f"{checked_target} 的 2-adic 阶为 {checked_val}，低于所需的 {req_2ad}"
                )
        if "target_bits" in request:
            require(order is not None, "提供 target_bits 须同时提供 order")
            tbits = _pos_float(request["target_bits"], "target_bits")
            out["target_bits"] = tbits
            if out["generic_dl_bits"] < tbits:
                issues.append(
                    f"通用离散对数平方根界 {out['generic_dl_bits']} 比特低于目标 {tbits} 比特"
                )
        out["ok"] = not issues
        out["issues"] = issues
        out["scope"] = "只校验素性、子群整除与余因子、2-adic FFT 阶及通用群平方根界，不替代数域筛法、配对嵌入度或具体曲线/同源密码分析"
        return out

    if mode == "birthday":
        fields(
            request,
            "mode domain_bits",
            "queries queries_log2 target_bits sponge_capacity_bits",
        )
        dbits = request["domain_bits"]
        require(type(dbits) is int and 1 <= dbits <= 4096, "domain_bits 须为 1–4096 的整数")
        require(
            ("queries" in request) != ("queries_log2" in request),
            "queries 与 queries_log2 须且仅须提供其一",
        )
        if "queries" in request:
            q = _pos_int_expr(request["queries"], "queries", minimum=1)
            q_log2 = math.log2(q)
            if q == 1:
                bound_log2 = None
            else:
                bound_log2 = round(min(0.0, math.log2(q) + math.log2(q - 1) - 1.0 - dbits), 4)
        else:
            q_log2 = request["queries_log2"]
            require(
                type(q_log2) in (int, float) and math.isfinite(q_log2) and 0 <= q_log2 <= 4096,
                "queries_log2 须为 0–4096 的有限非负数",
            )
            q_log2 = float(q_log2)
            bound_log2 = round(min(0.0, 2.0 * q_log2 - 1.0 - dbits), 4)
        issues = []
        threshold = round(dbits / 2.0, 4)
        out = {
            "mode": mode,
            "domain_bits": dbits,
            "queries_log2": round(q_log2, 4),
            "birthday_threshold_log2": threshold,
            "collision_bound_log2": bound_log2,
        }
        if bound_log2 is not None and bound_log2 >= -1.0:
            issues.append(f"查询量达到或接近生日界（上界 2^({bound_log2})）")
        if "target_bits" in request:
            tbits = _pos_float(request["target_bits"], "target_bits")
            out["target_bits"] = tbits
            if bound_log2 is not None and bound_log2 > -tbits:
                issues.append(
                    f"生日碰撞上界 2^({bound_log2}) 超过目标安全界 2^(-{tbits})"
                )
        if "sponge_capacity_bits" in request:
            cap = request["sponge_capacity_bits"]
            require(type(cap) is int and 1 <= cap <= 4096, "sponge_capacity_bits 须为 1–4096 的整数")
            sp_bound = round(min(0.0, 2.0 * q_log2 - 1.0 - cap), 4)
            out["sponge"] = {
                "capacity_bits": cap,
                "generic_security_bits": round(cap / 2.0, 4),
                "distinguishing_bound_log2": sp_bound,
            }
            if "target_bits" in request and sp_bound > -out["target_bits"]:
                issues.append(
                    f"海绵结构容量界 2^({sp_bound}) 超过目标安全界 2^(-{out['target_bits']})"
                )
        out["ok"] = not issues
        out["issues"] = issues
        out["scope"] = "只计算给定查询量下的标准生日碰撞/海绵容量通用上界，不替代具体差分、线性、代数或结构化攻击分析"
        return out

    if mode == "soundness":
        fields(request, "mode components", "fiat_shamir_queries target_bits")
        comps = request["components"]
        require(isinstance(comps, list) and comps, "components 须为非空数组")
        total = Fraction(0)
        details = []
        for comp in comps:
            fields(comp, "name", "probability degree field_size repetitions multiplier")
            cname = string(comp["name"], "name")
            has_prob = "probability" in comp
            has_sz = "degree" in comp or "field_size" in comp
            require(has_prob != has_sz, f"{cname} 须在 probability 与 (degree, field_size) 中二选一")
            if has_prob:
                base = _parse_prob(comp["probability"], f"{cname}.probability")
            else:
                require("degree" in comp and "field_size" in comp, f"{cname} 须同时提供 degree 与 field_size")
                deg = comp["degree"]
                require(type(deg) is int and deg >= 0, f"{cname}.degree 须为非负整数")
                fsize = _pos_int_expr(comp["field_size"], f"{cname}.field_size", minimum=2)
                base = min(Fraction(1), Fraction(deg, fsize))
            reps = comp.get("repetitions", 1)
            require(type(reps) is int and 1 <= reps <= 1024, f"{cname}.repetitions 须为 1–1024 的整数")
            mult = _pos_int_expr(comp.get("multiplier", 1), f"{cname}.multiplier", minimum=1)
            err = min(Fraction(1), (base**reps) * mult)
            total += err
            details.append({"name": cname, "error": _format_prob(err)})
        interactive = min(Fraction(1), total)
        out = {
            "mode": mode,
            "components": details,
            "interactive_soundness": _format_prob(interactive),
        }
        effective = interactive
        if "fiat_shamir_queries" in request:
            q_fs = _pos_int_expr(request["fiat_shamir_queries"], "fiat_shamir_queries", minimum=1)
            fs_err = min(Fraction(1), interactive * q_fs)
            out["fiat_shamir_queries_log2"] = round(math.log2(q_fs), 4)
            out["fiat_shamir_soundness"] = _format_prob(fs_err)
            effective = fs_err
        issues = []
        if "target_bits" in request:
            tbits = _pos_float(request["target_bits"], "target_bits")
            out["target_bits"] = tbits
            eff_log2 = _log2_ratio(effective.numerator, effective.denominator)
            if eff_log2 is not None and eff_log2 > -tbits:
                issues.append(
                    f"可靠性误差上界 2^({eff_log2}) 超过目标安全界 2^(-{tbits})"
                )
        out["ok"] = not issues
        out["issues"] = issues
        out["scope"] = "只合成给定误差项的精确有理数与对数上界（Schwartz-Zippel、并行重复与单轮 Fiat-Shamir 乘子），多轮 Fiat-Shamir 状态恢复与知识提取仍需另证"
        return out

    if mode == "renyi":
        fields(
            request,
            "mode order samples",
            "divergence log2_divergence gaussian_shift base_bits target_event_log2 target_bits",
        )
        alpha = _pos_float(request["order"], "order")
        require(alpha > 1.0, "Rényi 阶 order 须严格大于 1")
        samples = _pos_int_expr(request["samples"], "samples", minimum=1)
        has_div = "divergence" in request
        has_log2 = "log2_divergence" in request
        has_gauss = "gaussian_shift" in request
        require(
            sum((has_div, has_log2, has_gauss)) == 1,
            "divergence、log2_divergence 与 gaussian_shift 须且仅须提供其一",
        )
        require(
            ("base_bits" in request) != ("target_event_log2" in request),
            "base_bits 与 target_event_log2 须且仅须提供其一",
        )
        if "base_bits" in request:
            base_bits = _pos_float(request["base_bits"], "base_bits")
            event_log2 = -base_bits
        else:
            ev = request["target_event_log2"]
            require(
                type(ev) in (int, float) and math.isfinite(ev) and ev <= 0.0,
                "target_event_log2 须为非正有限数",
            )
            event_log2 = float(ev)
            base_bits = -event_log2

        optimal_hint = None
        if has_div:
            div_val = _pos_float(request["divergence"], "divergence")
            require(div_val >= 1.0, "Rényi 散度 divergence 须 >= 1")
            log2_div = math.log2(div_val)
        elif has_log2:
            lv = request["log2_divergence"]
            require(
                type(lv) in (int, float) and math.isfinite(lv) and lv >= 0.0,
                "log2_divergence 须为非负有限数",
            )
            log2_div = float(lv)
        else:
            gs = request["gaussian_shift"]
            fields(gs, "shift_norm sigma")
            shift = _nonneg_float(gs["shift_norm"], "gaussian_shift.shift_norm")
            sigma = _pos_float(gs["sigma"], "gaussian_shift.sigma")
            coeff_per_alpha = (shift * shift) / (2.0 * sigma * sigma * math.log(2.0))
            log2_div = alpha * coeff_per_alpha
            total_c = samples * coeff_per_alpha
            if total_c > 0.0 and base_bits > total_c:
                opt_alpha = math.sqrt(base_bits / total_c)
                opt_bits = (math.sqrt(base_bits) - math.sqrt(total_c)) ** 2
                optimal_hint = {
                    "optimal_order": round(opt_alpha, 4),
                    "optimal_effective_bits": round(opt_bits, 4),
                }
            elif total_c >= base_bits and base_bits > 0.0:
                optimal_hint = {
                    "optimal_order": None,
                    "optimal_effective_bits": 0.0,
                    "note": "样本累积散度已超过基础安全比特，任意 α > 1 均给出平凡界",
                }

        total_log2_div = samples * log2_div
        post_log2 = ((alpha - 1.0) / alpha) * (event_log2 + total_log2_div)
        vacuous = post_log2 >= 0.0
        effective_bits = 0.0 if vacuous else -post_log2
        bit_loss = post_log2 - event_log2
        issues = []
        if vacuous:
            issues.append(f"Rényi 转换后事件上界 2^({round(post_log2, 4)}) ≥ 1，安全界退化为平凡上界")
        if "target_bits" in request:
            tbits = _pos_float(request["target_bits"], "target_bits")
            if effective_bits < tbits:
                issues.append(
                    f"Rényi 转换后有效安全比特 {round(effective_bits, 4)} 低于目标 {tbits} 比特"
                )
        out = {
            "mode": mode,
            "order": round(alpha, 6),
            "samples": samples,
            "per_sample_log2_div": round(log2_div, 6),
            "total_log2_div": round(total_log2_div, 6),
            "base_event_log2": round(event_log2, 4),
            "post_event_log2": round(post_log2, 4),
            "effective_security_bits": round(effective_bits, 4),
            "bit_loss": round(bit_loss, 4),
            "vacuous": vacuous,
            "ok": not issues,
            "issues": issues,
            "scope": "仅按 Rényi 概率保持不等式 P(E) ≤ (Q(E)·R_α^Q)^((α-1)/α) 复算安全比特损耗；独立性、平滑参数与离散高斯尾截断仍需另证",
        }
        if "target_bits" in request:
            out["target_bits"] = _pos_float(request["target_bits"], "target_bits")
        if optimal_hint is not None:
            out["gaussian_shift_optimum"] = optimal_hint
        return out

    if mode == "game_sweep":
        return _check_game_sweep(request)
    if mode == "game_hop":
        return _check_game_hop(request)

    raise ValueError(
        f"未知 crypto 模式 {mode}，可选 field_group、birthday、soundness、renyi、game_hop、game_sweep"
    )


def _nonneg_float(value, field):
    if type(value) is int:
        require(value >= 0, f"{field} 须为非负数")
        return float(value)
    if type(value) is float:
        require(math.isfinite(value) and value >= 0.0, f"{field} 须为有限非负数")
        return value
    if isinstance(value, str) and re.fullmatch(r"\d+(?:/[1-9]\d*)?", value.strip()):
        val = float(Fraction(value.strip()))
        require(val >= 0.0, f"{field} 须为非负数")
        return val
    raise ValueError(f"{field} 须为非负整数、非负浮点数或非负分数字符串")


def _parse_concrete_num(value, field):
    """Parse a concrete non-negative number including 2^k, 2^-k, or a/2^k strings."""
    if type(value) is int:
        require(value >= 0, f"{field} 须为非负数")
        return float(value)
    if type(value) is float:
        require(math.isfinite(value) and value >= 0.0, f"{field} 须为有限非负数")
        return value
    if isinstance(value, str):
        text = value.strip()
        m_pow = re.fullmatch(r"2\^(-?\d+)", text)
        if m_pow:
            exp = int(m_pow.group(1))
            require(-1000 <= exp <= 1000, f"{field} 的 2 的幂指数须在 -1000..1000 之间")
            return math.ldexp(1.0, exp)
        if "/" in text:
            num_s, den_s = [p.strip() for p in text.split("/", 1)]
            num = _parse_concrete_num(num_s, f"{field} 分子")
            den = _parse_concrete_num(den_s, f"{field} 分母")
            require(den > 0.0, f"{field} 分母须为正数")
            val = num / den
            require(math.isfinite(val), f"{field} 数值溢出")
            return val
        if re.fullmatch(r"\d+(?:\.\d+)?(?:[eE][+-]?\d+)?", text):
            val = float(text)
            require(math.isfinite(val) and val >= 0.0, f"{field} 须为有限非负数")
            return val
    raise ValueError(f"{field} 须为非负数、分数或 2^k 字符串")


def _try_concrete_or_poly(value, field, subs):
    """Parse an advantage/query term into (symbolic_str, concrete_float_or_None)."""
    if type(value) in (int, float):
        num = _parse_concrete_num(value, field)
        return str(value), num
    if isinstance(value, str):
        text = value.strip()
        try:
            num = _parse_concrete_num(text, field)
            return text, num
        except ValueError:
            pass
        if text.count("/") == 1:
            num_s, den_s = [p.strip() for p in text.split("/", 1)]
            try:
                den_val = _parse_concrete_num(den_s, f"{field} 分母")
            except ValueError:
                den_val = None
            if den_val is not None and den_val > 0.0:
                num_sym, num_val = _try_concrete_or_poly(num_s, f"{field} 分子", subs)
                conc = None if num_val is None else num_val / den_val
                if conc is not None:
                    require(math.isfinite(conc), f"{field} 数值溢出")
                return f"({num_sym})/({den_s})", conc
    poly = _parse_poly(value)
    sym = _poly_format(poly)
    if subs is None:
        return sym, None
    total = 0.0
    for mono, coeff in poly.items():
        term = float(coeff)
        for var, exp in mono:
            if var not in subs:
                return sym, None
            term *= subs[var] ** exp
        total += term
    require(math.isfinite(total), f"{field} 代入后数值溢出")
    return sym, total


GAME_HOP_KINDS = (
    "identical",
    "identical_until_bad",
    "statistical",
    "computational",
    "hybrid",
    "renyi",
    "qrom_o2h",
)


def screen_routes(request):
    """Group identical work orders and run each shared numerical probe once."""
    fields(request, "routes")
    routes = request["routes"]
    require(isinstance(routes, list) and 1 <= len(routes) <= 4, "需要 1–4 个拟议任务")
    seen = {}
    probes = {}
    results = {}
    for route in routes:
        fields(route, "id goal model assumptions method test", "probe")
        label = string(route["id"], "id")
        require(label not in results, f"任务编号重复 {label}")
        for key in ("goal", "model", "assumptions", "method", "test"):
            string(route[key], key)
        signature = json.dumps({k: v for k, v in route.items() if k != "id"},
                               sort_keys=True, allow_nan=False)
        if signature in seen:
            results[label] = {"action": "merge", "into": seen[signature]}
            continue
        seen[signature] = label
        row = results[label] = {"action": "explore"}
        if "probe" not in route:
            continue
        probe = route["probe"]
        require(isinstance(probe, dict) and probe.get("mode") == "game_sweep",
                "probe 需要 game_sweep 输入")
        fingerprint = json.dumps(probe, sort_keys=True, allow_nan=False)
        if fingerprint not in probes:
            report = crypto(probe)
            failed = {k: case["issues"] for k, case in report["cases"].items() if not case["ok"]}
            probes[fingerprint] = (label, failed)
        owner, failures = probes[fingerprint]
        row["probe_owner"] = owner
        if failures:
            row["action"] = "inspect"
            if owner == label:
                row["failed_cases"] = failures
    return {"routes": results, "distinct_probes": len(probes),
            "scope": "仅合并字段完全相同的工作。inspect 需复核界与模型，不能据此否定命题或代替独立验证。"}


def _check_game_sweep(request):
    """Screen a shared game chain without repeating hop traces in every row."""
    fields(request, "mode games cases", "final_advantage resources")
    cases = request["cases"]
    require(isinstance(cases, list) and 1 <= len(cases) <= 256, "cases 须含 1–256 组参数")
    shared = {k: v for k, v in request.items() if k not in ("mode", "cases")}
    rows = {}
    for case in cases:
        fields(case, "id substitutions target_bits")
        label = string(case["id"], "case.id")
        require(label not in rows, f"重复参数组 {label}")
        try:
            check = _check_game_hop(dict(
                shared, mode="game_hop", substitutions=case["substitutions"],
                target_bits=case["target_bits"],
            ))
        except (ValueError, OverflowError) as exc:
            raise ValueError(f"{label}: {exc}") from exc
        rows[label] = {k: check[k] for k in (
            "ok", "issues", "target_bits", "concrete_advantage",
            "concrete_advantage_log2", "vacuous",
        ) if k in check}
    result = {k: check[k] for k in (
        "start_game", "end_game", "hop_count", "assumptions", "resources", "scope",
    ) if k in check}
    result.update(mode="game_sweep", cases=rows, ok=all(row["ok"] for row in rows.values()))
    return result


def _check_game_hop(request):
    fields(request, "mode games", "final_advantage substitutions target_bits resources")
    hops = request["games"]
    require(isinstance(hops, list) and hops, "games 须为非空游戏跳转数组")
    subs = None
    if "substitutions" in request:
        raw_subs = request["substitutions"]
        require(isinstance(raw_subs, dict), "substitutions 须为变量到数值的映射")
        subs = {string(k, "var"): _parse_concrete_num(v, f"substitutions.{k}") for k, v in raw_subs.items()}

    visited = set()
    prev_to = None
    parsed_hops = []
    assumptions = []
    costs = []
    all_concrete = True
    has_non_additive = False

    for idx, hop in enumerate(hops):
        fields(
            hop,
            "from to kind",
            "delta hybrids assumption bad_event renyi_order renyi_div renyi_log2 samples queries extract_bound o2h_variant cost note",
        )
        src = string(hop["from"], f"games[{idx}].from")
        dst = string(hop["to"], f"games[{idx}].to")
        kind = string(hop["kind"], f"games[{idx}].kind")
        require(kind in GAME_HOP_KINDS, f"未知游戏跳转类型 {kind}，可选 {list(GAME_HOP_KINDS)}")
        require(src != dst, f"游戏跳转不能自环 {src} -> {dst}")
        if prev_to is None:
            visited.add(src)
        else:
            require(src == prev_to, f"游戏链断裂：上一步结束于 {prev_to}，本步起始于 {src}")
        require(dst not in visited, f"游戏跳转链存在循环 {dst}")
        visited.add(dst)
        prev_to = dst

        if "cost" in hop:
            raw_cost = hop["cost"]
            require(isinstance(raw_cost, dict), f"games[{idx}].cost 须为系数表")
            costs.append({string(k, "cost"): _parse_poly(v) for k, v in raw_cost.items()})

        entry = {"from": src, "to": dst, "kind": kind}
        if kind == "identical":
            if "delta" in hop:
                sym, num = _try_concrete_or_poly(hop["delta"], f"games[{idx}].delta", subs)
                require(sym == "0" or num == 0.0, "identical 跳转不允许非零区分优势")
            entry.update(mode="additive", symbolic="0", concrete=0.0)
        elif kind in ("identical_until_bad", "statistical", "computational"):
            if kind == "identical_until_bad":
                entry["bad_event"] = string(hop.get("bad_event"), f"games[{idx}].bad_event")
            elif kind == "computational":
                assump = string(hop.get("assumption"), f"games[{idx}].assumption")
                entry["assumption"] = assump
                assumptions.append(assump)
            require("delta" in hop, f"{kind} 跳转必须提供 delta")
            sym, num = _try_concrete_or_poly(hop["delta"], f"games[{idx}].delta", subs)
            if num is None:
                all_concrete = False
            entry.update(mode="additive", symbolic=sym, concrete=num)
        elif kind == "hybrid":
            require("hybrids" in hop and "delta" in hop, "hybrid 跳转必须提供 hybrids 与 delta")
            h_sym, h_num = _try_concrete_or_poly(hop["hybrids"], f"games[{idx}].hybrids", subs)
            d_sym, d_num = _try_concrete_or_poly(hop["delta"], f"games[{idx}].delta", subs)
            if h_num is not None:
                require(h_num >= 1.0, "hybrids 须 >= 1")
            if h_num is None or d_num is None:
                all_concrete = False
                conc = None
            else:
                conc = h_num * d_num
            entry.update(mode="additive", symbolic=f"({h_sym})*({d_sym})", concrete=conc)
        elif kind == "qrom_o2h":
            require(
                "queries" in hop and "extract_bound" in hop,
                "qrom_o2h 跳转必须提供 queries 与 extract_bound",
            )
            variant = hop.get("o2h_variant", "standard")
            require(
                variant in ("standard", "semi_classical"),
                "o2h_variant 须为 standard 或 semi_classical",
            )
            q_sym, q_num = _try_concrete_or_poly(hop["queries"], f"games[{idx}].queries", subs)
            e_sym, e_num = _try_concrete_or_poly(
                hop["extract_bound"], f"games[{idx}].extract_bound", subs
            )
            if variant == "standard":
                sym = f"2*({q_sym})*sqrt({e_sym})"
                conc = None if (q_num is None or e_num is None) else 2.0 * q_num * math.sqrt(e_num)
            else:
                sym = f"2*sqrt(({q_sym})*({e_sym}))"
                conc = None if (q_num is None or e_num is None) else 2.0 * math.sqrt(q_num * e_num)
            if conc is None:
                all_concrete = False
            entry.update(mode="additive", o2h_variant=variant, symbolic=sym, concrete=conc)
        else:  # renyi
            has_non_additive = True
            require("renyi_order" in hop, "renyi 跳转必须提供 renyi_order")
            alpha = _pos_float(hop["renyi_order"], f"games[{idx}].renyi_order")
            require(alpha > 1.0, "renyi_order 须严格大于 1")
            require(
                ("renyi_div" in hop) != ("renyi_log2" in hop),
                "renyi 跳转须在 renyi_div 与 renyi_log2 中二选一",
            )
            samples = _pos_int_expr(hop.get("samples", 1), f"games[{idx}].samples", minimum=1)
            if "renyi_div" in hop:
                rdiv = _pos_float(hop["renyi_div"], f"games[{idx}].renyi_div")
                require(rdiv >= 1.0, "renyi_div 须 >= 1")
                log2_r = math.log2(rdiv)
            else:
                rl = hop["renyi_log2"]
                require(
                    type(rl) in (int, float) and math.isfinite(rl) and rl >= 0.0,
                    "renyi_log2 须为非负有限数",
                )
                log2_r = float(rl)
            total_log2_r = samples * log2_r
            entry.update(
                mode="renyi",
                renyi_order=alpha,
                samples=samples,
                total_log2_div=total_log2_r,
                symbolic=f"(P({dst}) * 2^{round(total_log2_r, 4)})^(({round(alpha - 1.0, 4)})/{round(alpha, 4)})",
            )
        parsed_hops.append(entry)

    # Final game advantage.
    final_sym, final_num = _try_concrete_or_poly(
        request.get("final_advantage", 0), "final_advantage", subs
    )
    if final_num is None:
        all_concrete = False

    # Build symbolic backward composition string and optional concrete numeric evaluation.
    sym_expr = final_sym
    conc_val = final_num if all_concrete else None
    for entry in reversed(parsed_hops):
        if entry["mode"] == "additive":
            if entry["symbolic"] != "0":
                sym_expr = entry["symbolic"] if sym_expr == "0" else f"{entry['symbolic']} + {sym_expr}"
            if conc_val is not None:
                conc_val = conc_val + entry["concrete"]
        else:
            alpha = entry["renyi_order"]
            exp = (alpha - 1.0) / alpha
            tot_log2 = entry["total_log2_div"]
            sym_expr = f"(({sym_expr}) * 2^{round(tot_log2, 4)})^({round(exp, 6)})"
            if conc_val is not None:
                if conc_val <= 0.0:
                    conc_val = 0.0
                else:
                    post_log2 = exp * (math.log2(conc_val) + tot_log2)
                    conc_val = math.ldexp(1.0, 0) if post_log2 >= 0.0 else 2.0 ** post_log2

    issues = []
    out = {
        "mode": "game_hop",
        "start_game": parsed_hops[0]["from"],
        "end_game": parsed_hops[-1]["to"],
        "hop_count": len(parsed_hops),
        "has_non_additive_hops": has_non_additive,
        "assumptions": sorted(set(assumptions)),
        "composed_symbolic": sym_expr,
        "hops": [
            {k: v for k, v in h.items() if k != "mode"}
            for h in parsed_hops
        ],
    }

    if conc_val is not None:
        vacuous = conc_val >= 1.0
        conc_log2 = None if conc_val <= 0.0 else round(math.log2(conc_val), 4)
        out["concrete_advantage"] = conc_val
        out["concrete_advantage_log2"] = conc_log2
        out["vacuous"] = vacuous
        if vacuous:
            issues.append(f"具体代入后总优势上界为 {conc_val:.6g} ≥ 1，安全界在当前参数下退化为平凡界（vacuous）")
        if "target_bits" in request:
            tbits = _pos_float(request["target_bits"], "target_bits")
            out["target_bits"] = tbits
            if conc_val > 2.0 ** (-tbits):
                issues.append(
                    f"具体优势上界 {conc_val!r} 超过目标安全界 2^(-{tbits})"
                )
    elif "target_bits" in request:
        out["target_bits"] = _pos_float(request["target_bits"], "target_bits")
        issues.append("提供了 target_bits 但存在未代入的符号变量，无法核验具体安全界")

    if "resources" in request:
        res = request["resources"]
        fields(res, "budget", "initial")
        total_res = {string(k, "term"): _parse_poly(v) for k, v in res.get("initial", {}).items()}
        for row_cost in costs:
            for key, value in row_cost.items():
                total_res[key] = _poly_add(total_res.get(key, {}), value)
        budget = {string(k, "term"): _parse_poly(v) for k, v in res["budget"].items()}
        res_missing = {}
        for k, v in total_res.items():
            diff = _poly_deficit(v, budget.get(k, {}))
            if diff:
                res_missing[k] = _poly_format(diff)
        out["resources"] = {
            "derived": {k: _poly_format(v) for k, v in total_res.items()},
            "deficit": res_missing,
            "within_budget": not res_missing,
        }
        if res_missing:
            issues.append(f"归约资源开销超出预算，缺口: {res_missing}")

    out["ok"] = not issues
    out["issues"] = issues
    out["scope"] = "只核验游戏链连续性、跳转类型必填依据（bad_event/assumption/O2H/Rényi）、自尾向首合成上界、具体参数平凡界退化与资源预算；每跳分布等价与模拟器一致性仍需独立证明复核"
    return out


FORMAL_EXTENSIONS = (".lean", ".ec", ".cv", ".ocv", ".pv", ".spthy")


def _strip_formal_comments(text, ext):
    """Strip language-specific comments and string literals so static scans avoid false positives."""
    out = []
    i, n = 0, len(text)
    if ext == ".lean":
        block_depth = 0
        in_str = False
        while i < n:
            ch = text[i]
            nxt = text[i : i + 2]
            if block_depth > 0:
                if nxt == "/-":
                    block_depth += 1
                    i += 2
                elif nxt == "-/":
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
            if nxt == "/-":
                block_depth = 1
                i += 2
            elif nxt == "--":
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

    if ext in (".ec", ".cv", ".ocv", ".pv"):
        block_depth = 0
        in_str = False
        while i < n:
            ch = text[i]
            nxt = text[i : i + 2]
            if block_depth > 0:
                if nxt == "(*":
                    block_depth += 1
                    i += 2
                elif nxt == "*)":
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
            if nxt == "(*":
                block_depth = 1
                i += 2
            elif ch == '"':
                in_str = True
                out.append('""')
                i += 1
            else:
                out.append(ch)
                i += 1
        return "".join(out)

    # .spthy (C-style comments)
    in_block = False
    in_str = False
    while i < n:
        ch = text[i]
        nxt = text[i : i + 2]
        if in_block:
            if nxt == "*/":
                in_block = False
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
        if nxt == "/*":
            in_block = True
            i += 2
        elif nxt == "//":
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
    if re.search(r"\\(?:todo|fixme|TBD)\b|\b(?:TODO|FIXME|XXX|TBD)\b|\[citation needed\]", all_raw, re.IGNORECASE):
        issues.append("LaTeX 源码残留 TODO/FIXME/XXX/TBD 或 citation needed 标记")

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
    bib_keys = set(_extract_braced(all_clean, "bibitem"))
    for bpath in discovered_bibs:
        evidence(root_resolved, bpath)
        checked.append(bpath)
        btext = (root_resolved / bpath).read_text(encoding="utf-8")
        bib_keys.update(re.findall(r"@\w+\s*\{\s*([^,\s]+)\s*,", btext))
    if cited and (discovered_bibs or bib_keys):
        missing_cites = sorted(cited - bib_keys)
        if missing_cites:
            issues.append("存在未在 BibTeX 中定义的引用键: " + ", ".join(missing_cites))
        unused_bib = sorted(bib_keys - cited)
        if unused_bib:
            warnings.append(f"BibTeX 中有 {len(unused_bib)} 条未被正文明示引用的条目")
    elif cited and not discovered_bibs:
        issues.append("正文包含 \\cite 引用但未提供或发现 .bib 文件，无法核对文献键")

    # 4. Anonymity and internal-leakage scan.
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
            links = re.findall(r"https?://(?:www\.)?(?:github|gitlab)\.com/[A-Za-z0-9_.-]+(?:/[^\s{}]*)?",all_raw)
            if all(link in public_links for link in links):
                continue
        if re.search(pat,all_raw):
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
                if anonymous and meta_key == "Author" and val and not re.fullmatch(r"anonymous", val, re.IGNORECASE):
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
        mapped_nodes = set()
        for row in claims_map:
            fields(row, "node label")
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
            "tex_files": len(seen_tex),
            "bib_files": len(discovered_bibs),
            "labels": len(labels),
            "refs": len(refs),
            "citations": len(cited),
            "bib_entries": len(bib_keys),
        },
        "scope": "静态扫描源码交叉引用、文献键、匿名泄露、明文 PDF 元数据与编译日志；不替代人工阅读 PDF 版面与数学正确性复核",
    }


def numeric(data):
    """Exact rational expressions. The optional error bounds the left side."""
    import ast
    from fractions import Fraction
    import operator

    fields(
        data,
        "left right comparison variables unit reference_unit locator domain rounding origin",
        "error transform basis reference_basis",
    )
    for k in ("unit", "reference_unit", "locator", "domain", "rounding", "origin"):
        string(data[k], k)
    require(data["unit"] == data["reference_unit"], "口径不同，请先显式转换")
    if "basis" in data or "reference_basis" in data:
        require(
            string(data.get("basis"), "basis") == string(data.get("reference_basis"), "reference_basis"),
            "成本或测量口径不一致",
        )
    ops = {
        ast.Add: operator.add,
        ast.Sub: operator.sub,
        ast.Mult: operator.mul,
        ast.Div: operator.truediv,
        ast.Pow: operator.pow,
    }
    variables = data["variables"]
    require(isinstance(variables, dict) and len(variables) <= 32, "变量过多")

    def evaluate(expr):
        require(len(string(expr, "expression")) <= 512, "表达式过长")
        try:
            tree = ast.parse(expr, mode="eval")
        except SyntaxError as exc:
            raise ValueError("表达式语法错误") from exc
        require(len(list(ast.walk(tree))) <= 128, "表达式过大")

        def visit(n):
            if isinstance(n, ast.Constant) and type(n.value) is int:
                v = Fraction(n.value)
            elif isinstance(n, ast.Name) and n.id in variables:
                raw = str(variables[n.id])
                require(re.fullmatch(r"-?[0-9]{1,120}(/[1-9][0-9]{0,119})?", raw), "需要整数或分数")
                v = Fraction(raw)
            elif isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
                v = -visit(n.operand)
            elif isinstance(n, ast.BinOp) and type(n.op) in ops:
                a, b = visit(n.left), visit(n.right)
                if isinstance(n.op, ast.Pow):
                    require(b.denominator == 1 and abs(b) <= 256, "指数越界")
                try:
                    v = ops[type(n.op)](a, b)
                except ZeroDivisionError as exc:
                    raise ValueError("零分母") from exc
            else:
                raise ValueError("不支持的表达式")
            require(max(v.numerator.bit_length(), v.denominator.bit_length()) <= 4096, "数值越界")
            return v

        return visit(tree.body)

    x, y, err = map(evaluate, (data["left"], data["right"], data.get("error", "0")))
    require(err >= 0, "误差为负")
    cmp = {"<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge}
    require(data["comparison"] in cmp, "不支持的比较")
    lo, hi = x - err, x + err
    if "transform" in data:
        from decimal import Context, Decimal, ROUND_FLOOR, ROUND_CEILING

        function = data["transform"]
        require(function in ("ln", "exp"), "超越函数未支持")
        require(
            (function == "ln" and lo > 0) or (function == "exp" and -1000 <= lo <= hi <= 1000),
            "超越函数域或大小超限",
        )

        def outward(q, upper):
            ctx = Context(prec=80, rounding=ROUND_CEILING if upper else ROUND_FLOOR)
            arg = ctx.divide(Decimal(q.numerator), Decimal(q.denominator))
            # Decimal ln/exp round to nearest. Enclose with the adjacent representable values.
            value = ctx.ln(arg) if function == "ln" else ctx.exp(arg)
            if value.is_zero():
                return Fraction(0)
            return Fraction(ctx.next_plus(value) if upper else ctx.next_minus(value))

        lo, hi = outward(lo, False), outward(hi, True)
        x, err = (lo + hi) / 2, (hi - lo) / 2
    ends = {cmp[data["comparison"]](z, y) for z in (lo, hi)}
    return dict(
        left=str(x),
        right=str(y),
        error=str(err),
        verdict="unknown" if len(ends) > 1 else "pass" if True in ends else "fail",
    )


def venue_policy(v, now):
    from datetime import datetime

    fields(
        v,
        "kind identity track stage deadline rules pages class sections anonymous",
        "options fee registration_deadline registered page_scope abstract_words title_page source_bundle first_section",
    )
    strings(v.get("options", []), "options")
    for field in ("identity", "track", "stage", "class"):
        string(v[field], field)
    require(
        type(v["pages"]) is int and v["pages"] > 0 and type(v["anonymous"]) is bool,
        "需正整数页限和匿名要求",
    )
    strings(v["sections"], "sections")
    require(v["kind"] in ("conference", "journal", "internal"), "投稿类型无效")
    if v["kind"] == "internal":
        string(v["rules"].get("fallback"), "fallback")
        return
    if "fee" in v:
        fields(v["fee"], "currency amount")
        string(v["fee"]["currency"], "currency")
        require(type(v["fee"]["amount"]) is int and v["fee"]["amount"] >= 0, "费用无效")
    if "registration_deadline" in v:
        reg = datetime.fromisoformat(v["registration_deadline"])
        require(
            reg.utcoffset() is not None
            and (reg > datetime.fromisoformat(now) or v.get("registered") is True),
            "强制摘要注册截止已过",
        )
    require(v.get("page_scope", "all") in ("all", "body"), "页数口径不明")
    for field in ("title_page", "source_bundle"):
        require(type(v.get(field, False)) is bool, "文件规则须为布尔值")
    if "abstract_words" in v:
        require(type(v["abstract_words"]) is int and v["abstract_words"] > 0, "摘要上限无效")
    if "first_section" in v:
        string(v["first_section"], "first_section")
    if v["deadline"] == "rolling":
        require(v["kind"] == "journal", "仅期刊允许滚动投稿")
    else:
        deadline = datetime.fromisoformat(v["deadline"])
        require(
            deadline.utcoffset() is not None and deadline > datetime.fromisoformat(now),
            "截止已过或缺时区",
        )
    for group in "scope registration format length content anonymity ai dual fees".split():
        rule = v["rules"].get(group)
        fields(rule, "url locator checked value confirmed compatible")
        require(
            string(rule["url"], "url").startswith("https://")
            and rule["confirmed"] is True
            and rule["compatible"] is True,
            f"规则未核或冲突 {group}",
        )
        for field in ("locator", "value"):
            string(rule[field], field)
        require(
            datetime.fromisoformat(rule["checked"]).date() <= datetime.fromisoformat(now).date(),
            "核验日期异常",
        )


def valid_tolerance(value):
    return (type(value) is int and value == 0) or (
        isinstance(value, str) and bool(re.fullmatch(r"[0-9]{1,16}(?:\.[0-9]{1,80})?", value))
    )


def compare_output(actual, expected, tolerance):
    """Compare corresponding decimal fields as exact rationals, never floats."""
    from fractions import Fraction

    require(valid_tolerance(tolerance), "容差无效")
    if tolerance == 0:
        return dict(match=actual == expected, mode="bytes")
    left, right = actual.split(), expected.split()
    if not left or len(left) != len(right):
        return dict(match=False, reason="数值数量不符")
    bound = Fraction(tolerance)
    differences = []
    for index, (x, y) in enumerate(zip(left, right)):
        if not all(re.fullmatch(rb"-?[0-9]{1,120}(?:\.[0-9]{1,120})?", v) for v in (x, y)):
            return dict(match=False, reason="需要十进制数", index=index)
        delta = abs(Fraction(x.decode()) - Fraction(y.decode()))
        if delta > bound:
            differences.append(dict(index=index, delta=str(delta)))
    return dict(match=not differences, differences=differences, mode="absolute")


def rank_venues(data, now):
    """Only score candidates that satisfy the hard constraints."""
    from datetime import datetime

    fields(data, "candidates", "only ceiling")
    only = data.get("only")
    if only is not None:
        string(only, "only")
    budget = data.get("ceiling")
    if budget is not None:
        fields(budget, "currency amount")
        string(budget["currency"], "currency")
        require(type(budget["amount"]) is int and budget["amount"] >= 0, "费用上限无效")
    rows, seen, excluded = [], set(), []
    require(isinstance(data["candidates"], list), "候选须为列表")
    for item in data["candidates"]:
        fields(item, "policy scores reasons")
        policy = item["policy"]
        key = string(policy["identity"], "identity")
        require(key not in seen, "目标标识须区分届次和轨道")
        seen.add(key)
        try:
            require(not only or only == key, "用户限定其他目标")
            require(policy["kind"] != "internal", "内部报告不参加外投排序")
            venue_policy(policy, now)
            fee = policy.get("fee")
            if budget is not None:
                require(
                    fee and fee["currency"] == budget["currency"] and fee["amount"] <= budget["amount"],
                    "费用未知、币种不同或超限",
                )
        except (ValueError, KeyError, TypeError) as exc:
            excluded.append(dict(identity=key, reason=str(exc)))
            continue
        scores = item["scores"]
        require(
            isinstance(scores, list)
            and len(scores) == 5
            and all(type(x) is int and 0 <= x <= 5 for x in scores),
            "需要五项 0–5 分",
        )
        require(isinstance(item["reasons"], list) and len(item["reasons"]) == 5, "缺评分依据")
        for reason in item["reasons"]:
            string(reason, "reason")
        score = sum(x * w for x, w in zip(scores, [30, 25, 20, 15, 10 if fee else 0]))
        deadline = policy["deadline"]
        slack = float("inf") if deadline == "rolling" else datetime.fromisoformat(deadline).timestamp()
        rows.append(
            ((score, bool(fee), slack), dict(identity=key, score=score / 5, unknown_fee=not fee))
        )
    ranked = [row for _, row in sorted(rows, key=lambda x: x[0], reverse=True)]
    return dict(primary=ranked[0]["identity"] if ranked else None, ranked=ranked[:3], excluded=excluded)


def submission_profile(policy, profile, now):
    """Structured review of a concrete external target. No network or policy inference."""
    from datetime import datetime
    from urllib.parse import urlsplit

    fields(
        profile,
        "edition round audience similar timezone supplement template_version engine fonts columns "
        "appendix references keywords classification ethics conflict data links filenames "
        "preprint extension copyright artifacts ai_use ai_policy disclosure mandatory "
        "optional_costs human_pending template_files",
    )
    for key in set(profile) - {
        "template_files",
        "similar",
        "human_pending",
        "columns",
        "mandatory",
        "ai_use",
    }:
        string(profile[key], key)
    strings(profile["similar"], "similar", 1)
    strings(profile["human_pending"], "human_pending")
    strings(profile["ai_use"], "ai_use")
    require(type(profile["columns"]) is int and profile["columns"] > 0, "栏数无效")
    require(profile["ai_policy"] in ("allowed", "disclose", "prohibited"), "AI 政策未核实")
    require(not profile["ai_use"] or profile["ai_policy"] != "prohibited", "实际 AI 使用与政策冲突")
    require(profile["mandatory"] in ("none", "known", "unknown"), "费用状态不明")
    if profile["mandatory"] == "known":
        require("fee" in policy, "缺强制费用")
    if profile["mandatory"] == "unknown":
        require("fee" not in policy, "未知费用不能按已知费用计分")
    files = profile["template_files"]
    require(isinstance(files, dict), "模板清单无效")
    for path, sha in files.items():
        require(
            Path(path).name == path
            and path.endswith((".cls", ".sty", ".bst"))
            and re.fullmatch("[a-f0-9]{64}", sha),
            "模板文件摘要无效",
        )
    for name, rule in policy["rules"].items():
        url = urlsplit(rule["url"])
        require(
            url.scheme == "https" and url.hostname and not url.username and not url.password,
            f"规则来源缺少可核地址 {name}",
        )
        require(
            datetime.fromisoformat(rule["checked"]).date() <= datetime.fromisoformat(now).date(),
            "访问日期无效",
        )
    return profile
