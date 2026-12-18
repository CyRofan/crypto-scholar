"""Symbolic nonnegative polynomial reduction bounds, exact rational assertions, and output tolerances."""

import ast
import math
import operator
import re
from decimal import Context, Decimal, ROUND_CEILING, ROUND_FLOOR
from fractions import Fraction

from .core import _parse_concrete_num, fields, require, string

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


def numeric(data):
    """Exact rational expressions. The optional error bounds the left side."""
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
        function = data["transform"]
        require(function in ("ln", "exp"), "超越函数未支持")
        require(
            (function == "ln" and lo > 0) or (function == "exp" and -1000 <= lo <= hi <= 1000),
            "超越函数域或大小超限",
        )

        def outward(q, upper):
            ctx = Context(prec=80, rounding=ROUND_CEILING if upper else ROUND_FLOOR)
            arg = ctx.divide(Decimal(q.numerator), Decimal(q.denominator))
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


def valid_tolerance(value):
    return (type(value) is int and value == 0) or (
        isinstance(value, str) and bool(re.fullmatch(r"[0-9]{1,16}(?:\.[0-9]{1,80})?", value))
    )


def compare_output(actual, expected, tolerance, mode=None):
    """Compare corresponding decimal fields as exact rationals, never floats."""
    require(valid_tolerance(tolerance), "容差无效")
    if tolerance == 0:
        return dict(match=actual == expected, mode="bytes")
    if mode == "kv_numeric":
        def metrics(data):
            values = {}
            for token in data.split():
                key, sep, value = token.partition(b"=")
                if not sep or key in values or not re.fullmatch(rb"[A-Za-z_][\w.-]*", key):
                    return {}
                values[key] = value
            return values

        x, y = metrics(actual), metrics(expected)
        if not x or x.keys() != y.keys():
            return dict(match=False, reason="指标重复、缺失或格式错误")
        failed = [k.decode() for k in sorted(x) if not compare_output(x[k], y[k], tolerance)["match"]]
        return dict(mode=mode, match=not failed, failed=failed)
    require(mode is None, "未知比对模式")
    left, right = actual.split(), expected.split()
    if not left or len(left) != len(right):
        return dict(match=False, reason="数值数量不符")
    bound_val = Fraction(tolerance)
    differences = []
    for index, (x, y) in enumerate(zip(left, right)):
        if not all(re.fullmatch(rb"-?[0-9]{1,120}(?:\.[0-9]{1,120})?", v) for v in (x, y)):
            return dict(match=False, reason="需要十进制数", index=index)
        delta = abs(Fraction(x.decode()) - Fraction(y.decode()))
        if delta > bound_val:
            differences.append(dict(index=index, delta=str(delta)))
    return dict(match=not differences, differences=differences, mode="absolute")
