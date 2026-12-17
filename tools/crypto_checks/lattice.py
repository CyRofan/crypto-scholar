"""Deterministic lattice cryptography checks: ring/NTT, Gaussian, convolutions, smoothing, rejection sampling, Core-SVP."""

import math
import re
from fractions import Fraction

from .core import _is_prime, _log2_ratio, _parse_concrete_num, _pos_float, fields, require, string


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


def _check_ring_ntt(request):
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
        "mode": "ring_ntt",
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


def _check_gaussian(request):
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
        "mode": "gaussian",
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


def _check_convolution(request):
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
        "mode": "convolution",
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
                p_float = (
                    two_sided / denom
                    if denom.bit_length() < 1000
                    else 2.0 ** (math.log2(two_sided) - math.log2(denom))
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


def _check_smoothing(request):
    """Micciancio-Regev smoothing parameter upper bound eta_eps(Z^n) <= sqrt(ln(2n(1+1/eps))/pi)."""
    fields(request, "mode dimension epsilon", "convention value basis_gs_norm")
    dim = request["dimension"]
    require(type(dim) is int and dim >= 1, "dimension 须为正整数")
    eps = _parse_concrete_num(request["epsilon"], "epsilon")
    require(0.0 < eps < 1.0, "epsilon 须在 (0, 1) 内")
    gs_norm = _pos_float(request.get("basis_gs_norm", 1.0), "basis_gs_norm")
    # Standard MR07 Lemma 3.3 bound (in s-convention, where rho_s(x) = exp(-pi ||x||^2 / s^2)).
    eta_s = gs_norm * math.sqrt(math.log(2.0 * dim * (1.0 + 1.0 / eps)) / math.pi)
    root2pi = math.sqrt(2.0 * math.pi)
    eta_sigma = eta_s / root2pi
    issues = []
    out = {
        "mode": "smoothing",
        "dimension": dim,
        "epsilon_log2": round(math.log2(eps), 4),
        "basis_gs_norm": round(gs_norm, 8),
        "eta_s_upper_bound": round(eta_s, 8),
        "eta_sigma_upper_bound": round(eta_sigma, 8),
    }
    if "convention" in request or "value" in request:
        require("convention" in request and "value" in request, "convention 与 value 须同时提供")
        conv = string(request["convention"], "convention")
        require(conv in ("sigma", "s"), "convention 须为 sigma 或 s")
        val = _pos_float(request["value"], "value")
        actual_s = val * root2pi if conv == "sigma" else val
        actual_sigma = val if conv == "sigma" else val / root2pi
        out["actual_s"] = round(actual_s, 8)
        out["actual_sigma"] = round(actual_sigma, 8)
        out["satisfies_smoothing"] = actual_s >= eta_s
        if actual_s < eta_s:
            issues.append(
                f"采样参数低于平滑参数界：实际 s={actual_s:.4f} (σ={actual_sigma:.4f}) < "
                f"η_ε={eta_s:.4f} (σ_η={eta_sigma:.4f})"
            )
    out["ok"] = not issues
    out["issues"] = issues
    out["scope"] = "按 Micciancio-Regev 引理核算 η_ε(Λ) ≤ ||B̃||·√(ln(2n(1+1/ε))/π)（同时给出 s 与 σ 口径）；实际格基 Gram-Schmidt 范数须另证"
    return out


def _check_rejection_sampling(request):
    """Lyubashevsky rejection sampling repetition rate M = exp(12/alpha + 1/(2*alpha^2)) and norm checks."""
    fields(request, "mode shift_norm sigma", "max_repetitions renyi_order target_bits")
    shift = _pos_float(request["shift_norm"], "shift_norm")
    sigma = _pos_float(request["sigma"], "sigma")
    alpha = sigma / shift
    issues = []
    # Standard statistical rejection sampling (Lyubashevsky 2012, t = 12 for ~2^-100 statistical distance).
    exponent = 12.0 / alpha + 1.0 / (2.0 * alpha * alpha)
    if exponent > 700.0:
        m_stat = float("inf")
        issues.append(f"σ/T = {alpha:.4f} 过小，拒绝采样重复率 M 指数爆炸（exp({exponent:.1f})）")
    else:
        m_stat = math.exp(exponent)
    out = {
        "mode": "rejection_sampling",
        "shift_norm": shift,
        "sigma": sigma,
        "alpha": round(alpha, 6),
        "statistical_M": round(m_stat, 6) if math.isfinite(m_stat) else None,
        "statistical_acceptance_prob": round(1.0 / m_stat, 8) if math.isfinite(m_stat) else 0.0,
    }
    if "max_repetitions" in request:
        max_m = _pos_float(request["max_repetitions"], "max_repetitions")
        out["max_repetitions"] = max_m
        if not math.isfinite(m_stat) or m_stat > max_m:
            issues.append(f"标准拒绝采样期望重复率 M={m_stat:.4f} 超出上限 {max_m}")
    if "renyi_order" in request:
        r_order = _pos_float(request["renyi_order"], "renyi_order")
        require(r_order > 1.0, "renyi_order 须严格大于 1")
        # Rényi divergence of shifted Gaussian R_a(D_{v,sigma} || D_sigma) = exp(a * ||v||^2 / (2*sigma^2))
        log2_r = (r_order / (2.0 * alpha * alpha)) / math.log(2.0)
        out["renyi_per_signature_log2_div"] = round(log2_r, 6)
        if "target_bits" in request:
            tbits = _pos_float(request["target_bits"], "target_bits")
            # For 1 signature; multi-signature should use crypto renyi.
            eff = ((r_order - 1.0) / r_order) * (tbits - log2_r)
            out["single_sample_renyi_effective_bits"] = round(max(0.0, eff), 4)
    out["ok"] = not issues
    out["issues"] = issues
    out["scope"] = "按 Lyubashevsky 拒绝采样模型核算 α = σ/T、期望重复率 M = exp(12/α + 1/(2α²)) 及可选 Rényi 散度；具体截断与尾概率边界仍需另证"
    return out


def _delta0_from_beta(beta):
    """Standard Chen-Nguyen / Core-SVP asymptotic root Hermite factor delta_0(beta)."""
    return ((math.pi * beta) ** (1.0 / beta) * beta / (2.0 * math.pi * math.e)) ** (1.0 / (2.0 * (beta - 1.0)))


def _check_core_svp(request):
    """Heuristic Core-SVP sanity check for LWE/MLWE parameters (primal uSVP attack)."""
    fields(request, "mode n q sigma", "m target_bits quantum")
    n = request["n"]
    require(type(n) is int and 16 <= n <= 65536, "n 须为 16–65536 的整数（MLWE 请传入有效维度 n*k）")
    q = request["q"]
    require(type(q) is int and q >= 2, "q 须为 >= 2 的整数")
    sigma = _pos_float(request["sigma"], "sigma")
    max_m = request.get("m", 2 * n)
    require(type(max_m) is int and max_m >= 1, "m 须为正整数")
    quantum = request.get("quantum", False)
    require(type(quantum) is bool, "quantum 须为布尔值")
    log_q = math.log(q)

    # Primal uSVP condition: sigma * sqrt(beta) <= delta_0^(2*beta - d - 1) * q^(m/d)
    # where d = n + m + 1. Find smallest beta >= 50 achieving this for some m <= max_m.
    best_beta = None
    best_m = None
    for beta in range(50, min(2000, n + max_m)):
        log_delta = math.log(_delta0_from_beta(beta))
        # Optimal m minimizing rhs is roughly sqrt(n * log_q / log_delta) - n, clamped to [1, max_m].
        m_opt = int(round(math.sqrt(max(1.0, n * log_q / max(log_delta, 1e-12))) - n))
        candidates = sorted({max(1, min(max_m, m_opt + d)) for d in (-4, -2, -1, 0, 1, 2, 4)} | {1, max_m})
        for m_try in candidates:
            d = n + m_try + 1
            if beta >= d:
                continue
            lhs = math.log(sigma) + 0.5 * math.log(beta)
            rhs = (2 * beta - d - 1) * log_delta + (m_try / d) * log_q
            if lhs <= rhs:
                best_beta = beta
                best_m = m_try
                break
        if best_beta is not None:
            break

    issues = []
    classical_bits = round(0.292 * best_beta, 2) if best_beta else None
    quantum_bits = round(0.265 * best_beta, 2) if best_beta else None
    active_bits = quantum_bits if quantum else classical_bits
    if best_beta is None:
        issues.append("在搜索块大小范围内未找到有效 Core-SVP 攻击（参数可能极强或超出启发式区间）")
    elif "target_bits" in request:
        tbits = _pos_float(request["target_bits"], "target_bits")
        if active_bits < tbits:
            issues.append(
                f"Core-SVP 启发式安全估计 {active_bits} 比特（β={best_beta}）低于目标 {tbits} 比特"
            )
    out = {
        "mode": "core_svp",
        "effective_dim": n,
        "q": q,
        "sigma": sigma,
        "best_bkz_beta": best_beta,
        "best_samples_m": best_m,
        "classical_core_svp_bits": classical_bits,
        "quantum_core_svp_bits": quantum_bits,
        "ok": not issues,
        "issues": issues,
        "scope": "仅为 primal uSVP Core-SVP（0.292β / 0.265β）快速健全性初筛，不替代 Lattice Estimator、对偶攻击、稀疏秘密或代数/组合攻击评估",
    }
    if "target_bits" in request:
        out["target_bits"] = _pos_float(request["target_bits"], "target_bits")
    return out


def lattice(request):
    """Deterministic checks for lattice parameters, Gaussian conventions, convolutions, smoothing, rejection sampling, and Core-SVP."""
    require(isinstance(request, dict), "需要 JSON 对象")
    mode = string(request.get("mode"), "mode")
    dispatch = {
        "ring_ntt": _check_ring_ntt,
        "gaussian": _check_gaussian,
        "convolution": _check_convolution,
        "smoothing": _check_smoothing,
        "rejection_sampling": _check_rejection_sampling,
        "core_svp": _check_core_svp,
    }
    if mode in dispatch:
        return dispatch[mode](request)
    raise ValueError(
        f"未知 lattice 模式 {mode}，可选 {', '.join(dispatch)}"
    )
