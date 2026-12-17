"""Cross-domain deterministic crypto verifiers: field/group, birthday, soundness, Renyi, game hops, folding, symmetric attacks, threshold MPC, and route screening."""

import json
import math
from fractions import Fraction

from .core import (
    _format_prob,
    _is_prime,
    _log2_ratio,
    _nonneg_float,
    _parse_concrete_num,
    _parse_prob,
    _pos_float,
    _pos_int_expr,
    _two_adicity,
    fields,
    require,
    string,
)
from .poly import _parse_poly, _poly_add, _poly_deficit, _poly_format, _try_concrete_or_poly

GAME_HOP_KINDS = (
    "identical",
    "identical_until_bad",
    "statistical",
    "computational",
    "hybrid",
    "renyi",
    "qrom_o2h",
    "forking",
    "multi_instance",
)


def _check_field_group(request):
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
        "mode": "field_group",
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
            issues.append(f"{checked_target} 的 2-adic 阶为 {checked_val}，低于所需的 {req_2ad}")
    if "target_bits" in request:
        require(order is not None, "提供 target_bits 须同时提供 order")
        tbits = _pos_float(request["target_bits"], "target_bits")
        out["target_bits"] = tbits
        if out["generic_dl_bits"] < tbits:
            issues.append(f"通用离散对数平方根界 {out['generic_dl_bits']} 比特低于目标 {tbits} 比特")
    out["ok"] = not issues
    out["issues"] = issues
    out["scope"] = "只校验素性、子群整除与余因子、2-adic FFT 阶及通用群平方根界，不替代数域筛法、配对嵌入度或具体曲线/同源密码分析"
    return out


def _check_birthday(request):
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
        bound_log2 = None if q == 1 else round(min(0.0, math.log2(q) + math.log2(q - 1) - 1.0 - dbits), 4)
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
        "mode": "birthday",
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
            issues.append(f"生日碰撞上界 2^({bound_log2}) 超过目标安全界 2^(-{tbits})")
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
            issues.append(f"海绵结构容量界 2^({sp_bound}) 超过目标安全界 2^(-{out['target_bits']})")
    out["ok"] = not issues
    out["issues"] = issues
    out["scope"] = "只计算给定查询量下的标准生日碰撞/海绵容量通用上界，不替代具体差分、线性、代数或结构化攻击分析"
    return out


def _check_soundness(request):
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
        "mode": "soundness",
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
            issues.append(f"可靠性误差上界 2^({eff_log2}) 超过目标安全界 2^(-{tbits})")
    out["ok"] = not issues
    out["issues"] = issues
    out["scope"] = "只合成给定误差项的精确有理数与对数上界（Schwartz-Zippel、并行重复与单轮 Fiat-Shamir 乘子），多轮 Fiat-Shamir 状态恢复与知识提取仍需另证"
    return out


def _check_renyi(request):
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
            issues.append(f"Rényi 转换后有效安全比特 {round(effective_bits, 4)} 低于目标 {tbits} 比特")
    out = {
        "mode": "renyi",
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


def _check_folding(request):
    """ZK Folding / IVC error and witness-norm growth accumulation check."""
    fields(
        request,
        "mode steps field_size degree",
        "fiat_shamir_queries challenge_norm_bound initial_norm max_norm target_bits",
    )
    steps = request["steps"]
    require(type(steps) is int and 1 <= steps <= 10**6, "steps 须为 1–10^6 的整数")
    fsize = _pos_int_expr(request["field_size"], "field_size", minimum=2)
    deg = request["degree"]
    require(type(deg) is int and deg >= 1, "degree 须为正整数")
    per_step = min(Fraction(1), Fraction(deg, fsize))
    total_err = min(Fraction(1), per_step * steps)
    effective = total_err
    out = {
        "mode": "folding",
        "steps": steps,
        "per_step_error": _format_prob(per_step),
        "interactive_total_error": _format_prob(total_err),
    }
    if "fiat_shamir_queries" in request:
        q_fs = _pos_int_expr(request["fiat_shamir_queries"], "fiat_shamir_queries", minimum=1)
        effective = min(Fraction(1), total_err * q_fs)
        out["fiat_shamir_error"] = _format_prob(effective)
    issues = []
    if "target_bits" in request:
        tbits = _pos_float(request["target_bits"], "target_bits")
        out["target_bits"] = tbits
        eff_log2 = _log2_ratio(effective.numerator, effective.denominator)
        if eff_log2 is not None and eff_log2 > -tbits:
            issues.append(f"折叠累积可靠性误差 2^({eff_log2}) 超过目标 2^(-{tbits})")
    # Optional lattice/norm-based folding witness norm check: ||w_k|| <= B_0 * (1 + c)^k or linear.
    if "initial_norm" in request or "challenge_norm_bound" in request:
        require(
            "initial_norm" in request and "challenge_norm_bound" in request,
            "initial_norm 与 challenge_norm_bound 须同时提供",
        )
        b0 = _pos_float(request["initial_norm"], "initial_norm")
        c_norm = _pos_float(request["challenge_norm_bound"], "challenge_norm_bound")
        # Linear folding step w' = w1 + c*w2 => worst-case norm growth factor (1 + c_norm) per step if un-decomposed.
        log2_final_norm = math.log2(b0) + steps * math.log2(1.0 + c_norm)
        out["undecomposed_final_norm_log2"] = round(log2_final_norm, 4)
        if "max_norm" in request:
            m_norm = _parse_concrete_num(request["max_norm"], "max_norm")
            require(m_norm > 0.0, "max_norm 须为正数")
            max_log2 = math.log2(m_norm)
            out["max_norm_log2"] = round(max_log2, 4)
            if log2_final_norm > max_log2:
                issues.append(
                    f"未分解折叠范数增长达 2^({log2_final_norm:.2f})，超过允许上限 2^({max_log2:.2f})（需基分解/norm-reduction）"
                )
    out["ok"] = not issues
    out["issues"] = issues
    out["scope"] = "核算多步折叠的 Schwartz-Zippel 累积误差、可选 Fiat-Shamir 乘子与未分解范数指数增长；知识提取器重绕深度仍需另证"
    return out


def _check_symmetric_attack(request):
    """Non-triviality sanity check for symmetric cryptanalysis claims (time/data/memory vs generic bounds)."""
    fields(
        request,
        "mode key_bits block_bits time_log2 data_log2",
        "memory_log2 success_prob_log2 state_bits attack_kind",
    )
    k_bits = _pos_float(request["key_bits"], "key_bits")
    b_bits = _pos_float(request["block_bits"], "block_bits")
    t_log2 = _nonneg_float(request["time_log2"], "time_log2")
    d_log2 = _nonneg_float(request["data_log2"], "data_log2")
    m_log2 = _nonneg_float(request.get("memory_log2", 0.0), "memory_log2")
    sp_log2 = request.get("success_prob_log2", 0.0)
    require(
        type(sp_log2) in (int, float) and math.isfinite(sp_log2) and sp_log2 <= 0.0,
        "success_prob_log2 须为非正有限数",
    )
    kind = string(request.get("attack_kind", "key_recovery"), "attack_kind")
    require(kind in ("key_recovery", "distinguisher", "collision", "preimage"), "未知攻击类别")

    issues = []
    # Effective time adjusted by success probability (T / p).
    eff_time = t_log2 - float(sp_log2)
    if d_log2 > b_bits and kind in ("key_recovery", "distinguisher"):
        issues.append(f"数据复杂度 2^({d_log2}) 超过完整码本大小 2^({b_bits})，攻击在单密钥模型下不可行")
    if t_log2 < d_log2:
        issues.append(f"时间复杂度 2^({t_log2}) 低于数据复杂度 2^({d_log2})，违背读取输入下界")
    if kind == "key_recovery":
        generic = k_bits
        if eff_time >= generic:
            issues.append(f"有效时间复杂度 2^({eff_time:.2f}) 不低于穷举密钥界 2^({generic})，属于平凡攻击")
    elif kind == "collision":
        generic = b_bits / 2.0
        if eff_time >= generic:
            issues.append(f"碰撞攻击复杂度 2^({eff_time:.2f}) 不低于通用生日界 2^({generic})，属于平凡攻击")
    elif kind == "preimage":
        generic = b_bits
        if eff_time >= generic:
            issues.append(f"原像攻击复杂度 2^({eff_time:.2f}) 不低于穷举界 2^({generic})，属于平凡攻击")
    else:  # distinguisher
        generic = min(k_bits, b_bits)
        if eff_time >= generic:
            issues.append(f"区分攻击复杂度 2^({eff_time:.2f}) 不低于通用界 2^({generic})")
    if m_log2 > eff_time:
        issues.append(f"内存复杂度 2^({m_log2}) 超过时间复杂度 2^({eff_time:.2f})（若含离线预计算请单列预处理阶段）")
    margin = round(generic - eff_time, 4)
    return {
        "mode": "symmetric_attack",
        "attack_kind": kind,
        "effective_time_log2": round(eff_time, 4),
        "generic_bound_log2": round(generic, 4),
        "gain_bits": margin,
        "ok": not issues,
        "issues": issues,
        "scope": "仅核验对称密码分析的时间/数据/内存复杂度是否严格优于对应通用界与码本上限，不替代轮数、特征独立性与小规模实验验证",
    }


def _check_threshold(request):
    """Deterministic feasibility check for MPC / threshold cryptography corruption & liveness bounds."""
    fields(
        request,
        "mode parties corruption",
        "threshold network adversary setting",
    )
    n = request["parties"]
    f = request["corruption"]
    require(type(n) is int and n >= 2, "parties 须为 >= 2 的整数")
    require(type(f) is int and 0 <= f < n, "corruption 须为 [0, n-1] 的整数")
    network = string(request.get("network", "sync"), "network")
    require(network in ("sync", "async"), "network 须为 sync 或 async")
    adversary = string(request.get("adversary", "active"), "adversary")
    require(adversary in ("passive", "active"), "adversary 须为 passive 或 active")
    setting = string(request.get("setting", "computational"), "setting")
    require(setting in ("information_theoretic", "computational"), "setting 须为 information_theoretic 或 computational")

    issues = []
    if "threshold" in request:
        t = request["threshold"]
        require(type(t) is int and 1 <= t <= n, "threshold 须为 1..n 的整数")
        if t <= f:
            issues.append(f"重构门限 t={t} ≤ 腐败上限 f={f}，腐败方可直接重构秘密（隐私破坏）")
        if n - f < t:
            issues.append(f"诚实方数量 n-f={n - f} < 重构门限 t={t}，恶意方中止将导致协议失去活性（Liveness 破坏）")

    # Standard MPC feasibility thresholds.
    if setting == "information_theoretic":
        if adversary == "passive" and network == "sync" and not (2 * f < n):
            issues.append(f"信息论半诚实同步模型需要诚实多数（f < n/2），当前 f={f}, n={n}")
        if adversary == "active" and network == "sync" and not (3 * f < n):
            issues.append(f"无广播假设的信息论恶意同步模型通常需要 f < n/3，当前 f={f}, n={n}（若使用广播/可中止模型请显式声明）")
        if network == "async" and adversary == "active" and not (4 * f < n):
            issues.append(f"信息论异步恶意安全需要 f < n/4，当前 f={f}, n={n}")
    else:
        if network == "async" and adversary == "active" and not (3 * f < n):
            issues.append(f"计算安全异步恶意共识/MPC（含保证输出）需要 f < n/3，当前 f={f}, n={n}")

    return {
        "mode": "threshold",
        "parties": n,
        "corruption": f,
        "honest": n - f,
        "network": network,
        "adversary": adversary,
        "setting": setting,
        "ok": not issues,
        "issues": issues,
        "scope": "核验门限隐私/活性（f < t ≤ n-f）与经典同步/异步 MPC 容错边界；UC 可组合性、广播信道与自适应腐败仍需独立证明",
    }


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
        signature = json.dumps(
            {k: v for k, v in route.items() if k != "id"},
            sort_keys=True,
            allow_nan=False,
        )
        if signature in seen:
            results[label] = {"action": "merge", "into": seen[signature]}
            continue
        seen[signature] = label
        row = results[label] = {"action": "explore"}
        if "probe" not in route:
            continue
        probe = route["probe"]
        require(isinstance(probe, dict) and probe.get("mode") == "game_sweep", "probe 需要 game_sweep 输入")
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
    return {
        "routes": results,
        "distinct_probes": len(probes),
        "scope": "仅合并字段完全相同的工作。inspect 需复核界与模型，不能据此否定命题或代替独立验证。",
    }


def _check_game_sweep(request):
    """Screen a shared game chain without repeating hop traces in every row."""
    fields(request, "mode games cases", "final_advantage resources")
    cases = request["cases"]
    require(isinstance(cases, list) and 1 <= len(cases) <= 256, "cases 须含 1–256 组参数")
    shared = {k: v for k, v in request.items() if k not in ("mode", "cases")}
    rows = {}
    check = {}
    for case in cases:
        fields(case, "id substitutions target_bits")
        label = string(case["id"], "case.id")
        require(label not in rows, f"重复参数组 {label}")
        try:
            check = _check_game_hop(
                dict(
                    shared,
                    mode="game_hop",
                    substitutions=case["substitutions"],
                    target_bits=case["target_bits"],
                )
            )
        except (ValueError, OverflowError) as exc:
            raise ValueError(f"{label}: {exc}") from exc
        rows[label] = {
            k: check[k]
            for k in (
                "ok",
                "issues",
                "target_bits",
                "concrete_advantage",
                "concrete_advantage_log2",
                "vacuous",
                "bottleneck_hop",
            )
            if k in check
        }
    result = {
        k: check[k]
        for k in ("start_game", "end_game", "hop_count", "assumptions", "resources", "scope")
        if k in check
    }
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
            "delta hybrids assumption bad_event renyi_order renyi_div renyi_log2 samples queries "
            "extract_bound o2h_variant challenge_space instances tight cost note",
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
            require(variant in ("standard", "semi_classical"), "o2h_variant 须为 standard 或 semi_classical")
            q_sym, q_num = _try_concrete_or_poly(hop["queries"], f"games[{idx}].queries", subs)
            e_sym, e_num = _try_concrete_or_poly(hop["extract_bound"], f"games[{idx}].extract_bound", subs)
            if variant == "standard":
                sym = f"2*({q_sym})*sqrt({e_sym})"
                conc = None if (q_num is None or e_num is None) else 2.0 * q_num * math.sqrt(e_num)
            else:
                sym = f"2*sqrt(({q_sym})*({e_sym}))"
                conc = None if (q_num is None or e_num is None) else 2.0 * math.sqrt(q_num * e_num)
            if conc is None:
                all_concrete = False
            entry.update(mode="additive", o2h_variant=variant, symbolic=sym, concrete=conc)
        elif kind == "forking":
            # General Forking Lemma (Bellare-Neven): acc <= q/h + sqrt(q * frk).
            has_non_additive = True
            require("queries" in hop and "challenge_space" in hop, "forking 跳转必须提供 queries 与 challenge_space")
            q_sym, q_num = _try_concrete_or_poly(hop["queries"], f"games[{idx}].queries", subs)
            h_sym, h_num = _try_concrete_or_poly(hop["challenge_space"], f"games[{idx}].challenge_space", subs)
            if h_num is not None:
                require(h_num >= 2.0, "challenge_space 须 >= 2")
            if q_num is None or h_num is None:
                all_concrete = False
            entry.update(
                mode="forking",
                queries_sym=q_sym,
                queries_num=q_num,
                challenge_sym=h_sym,
                challenge_num=h_num,
                symbolic=f"({q_sym})/({h_sym}) + sqrt(({q_sym})*P({dst}))",
            )
        elif kind == "multi_instance":
            has_non_additive = True
            require("instances" in hop, "multi_instance 跳转必须提供 instances")
            n_sym, n_num = _try_concrete_or_poly(hop["instances"], f"games[{idx}].instances", subs)
            tight = hop.get("tight", False)
            require(type(tight) is bool, "tight 须为布尔值")
            if n_num is not None:
                require(n_num >= 1.0, "instances 须 >= 1")
            else:
                all_concrete = False
            entry.update(
                mode="multi_instance",
                instances_sym=n_sym,
                instances_num=n_num,
                tight=tight,
                symbolic=f"P({dst})" if tight else f"({n_sym})*P({dst})",
            )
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

    final_sym, final_num = _try_concrete_or_poly(request.get("final_advantage", 0), "final_advantage", subs)
    if final_num is None:
        all_concrete = False

    # Backward composition with per-hop bit-loss attribution.
    sym_expr = final_sym
    conc_val = final_num if all_concrete else None
    hop_attribution = []

    for entry in reversed(parsed_hops):
        before = conc_val
        if entry["mode"] == "additive":
            if entry["symbolic"] != "0":
                sym_expr = entry["symbolic"] if sym_expr == "0" else f"{entry['symbolic']} + {sym_expr}"
            if conc_val is not None:
                conc_val = conc_val + entry["concrete"]
        elif entry["mode"] == "forking":
            q_s, h_s = entry["queries_sym"], entry["challenge_sym"]
            sym_expr = f"({q_s})/({h_s}) + sqrt(({q_s})*({sym_expr}))"
            if conc_val is not None:
                conc_val = (entry["queries_num"] / entry["challenge_num"]) + math.sqrt(
                    entry["queries_num"] * max(0.0, conc_val)
                )
        elif entry["mode"] == "multi_instance":
            if not entry["tight"]:
                sym_expr = f"({entry['instances_sym']})*({sym_expr})"
                if conc_val is not None:
                    conc_val = entry["instances_num"] * conc_val
        else:  # renyi
            alpha = entry["renyi_order"]
            exp = (alpha - 1.0) / alpha
            tot_log2 = entry["total_log2_div"]
            sym_expr = f"(({sym_expr}) * 2^{round(tot_log2, 4)})^({round(exp, 6)})"
            if conc_val is not None:
                if conc_val <= 0.0:
                    conc_val = 0.0
                else:
                    post_log2 = exp * (math.log2(conc_val) + tot_log2)
                    conc_val = math.ldexp(1.0, 0) if post_log2 >= 0.0 else 2.0**post_log2

        if conc_val is not None:
            delta_val = conc_val - before
            bit_loss = None
            if before > 0.0 and conc_val > 0.0:
                bit_loss = round(max(0.0, math.log2(conc_val) - math.log2(before)), 4)
            hop_attribution.append(
                {
                    "hop": f"{entry['from']}->{entry['to']}",
                    "kind": entry["kind"],
                    "added_advantage": delta_val,
                    "bit_loss": bit_loss,
                    "post_log2": None if conc_val <= 0.0 else round(math.log2(conc_val), 4),
                }
            )
    hop_attribution.reverse()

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
            {
                k: v
                for k, v in h.items()
                if k not in ("mode", "queries_sym", "queries_num", "challenge_sym", "challenge_num", "instances_sym", "instances_num")
            }
            for h in parsed_hops
        ],
    }

    if conc_val is not None:
        vacuous = conc_val >= 1.0
        conc_log2 = None if conc_val <= 0.0 else round(math.log2(conc_val), 4)
        out["concrete_advantage"] = conc_val
        out["concrete_advantage_log2"] = conc_log2
        out["vacuous"] = vacuous
        if hop_attribution:
            out["bit_loss_breakdown"] = hop_attribution
            bottleneck = max(hop_attribution, key=lambda r: r["added_advantage"])
            if bottleneck["added_advantage"] > 0.0:
                out["bottleneck_hop"] = bottleneck["hop"]
        if vacuous:
            issues.append(f"具体代入后总优势上界为 {conc_val:.6g} ≥ 1，安全界在当前参数下退化为平凡界（vacuous）")
        if "target_bits" in request:
            tbits = _pos_float(request["target_bits"], "target_bits")
            out["target_bits"] = tbits
            if conc_val > 2.0 ** (-tbits):
                issues.append(f"具体优势上界 {conc_val!r} 超过目标安全界 2^(-{tbits})")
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
    out["scope"] = (
        "只核验游戏链连续性、跳转类型必填依据（bad_event/assumption/O2H/Rényi/forking/multi_instance）、"
        "自尾向首合成上界、逐跳瓶颈归因、具体参数平凡界退化与资源预算；每跳分布等价与模拟器一致性仍需独立证明复核"
    )
    return out


def crypto(request):
    """Deterministic checks for cross-domain crypto parameters, game hops, folding, symmetric attacks, and threshold MPC."""
    require(isinstance(request, dict), "需要 JSON 对象")
    mode = string(request.get("mode"), "mode")
    dispatch = {
        "field_group": _check_field_group,
        "birthday": _check_birthday,
        "soundness": _check_soundness,
        "renyi": _check_renyi,
        "game_hop": _check_game_hop,
        "game_sweep": _check_game_sweep,
        "folding": _check_folding,
        "symmetric_attack": _check_symmetric_attack,
        "threshold": _check_threshold,
    }
    if mode in dispatch:
        return dispatch[mode](request)
    raise ValueError(f"未知 crypto 模式 {mode}，可选 {', '.join(dispatch)}")
