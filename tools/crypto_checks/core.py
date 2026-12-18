"""Core primitives, constants, evidence validation, and cryptography contract schemas."""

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

# Security models ordered by idealized-oracle hierarchy for deterministic downgrade detection.
SECURITY_MODELS = (
    "standard",
    "qrom",
    "rom",
    "icm",
    "agm",
    "ggm",
    "uc",
    "hybrid",
)

# Idealized models that a "standard" model claim must never silently depend on.
IDEALIZED_MODELS = frozenset(("qrom", "rom", "icm", "agm", "ggm"))

BOUND_TYPES = ("asymptotic", "concrete", "heuristic", "impossibility")

# Canonical cryptography failure modes for Cogentic process adaptation & directive convergence.
CRYPTO_FAILURE_MODES = (
    "vacuous-concrete-bound",
    "qrom-o2h-loss",
    "renyi-order-misuse",
    "forking-rewinding-loss",
    "adaptive-reprogramming",
    "model-downgrade",
    "assumption-gap",
    "gaussian-convention-mismatch",
    "smoothing-violation",
    "independence-violation",
    "novelty-covered",
    "formal-placeholder",
    "parameter-infeasible",
    "oracle-consistency",
    "hybrid-order-mismatch",
)


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "JSON 对象出现重复键")
    return obj


def require(ok, message, code=None, **details):
    if not ok:
        if code:
            from workflow_errors import WorkflowError
            raise WorkflowError(message, code, **details)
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
    require(not missing and not extra, f"缺字段 {sorted(missing)}，多余字段 {sorted(extra)}",
            "E_INPUT_FIELDS", field=next(iter(sorted(missing or extra)), None), expected=required)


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


def validate_crypto_contract(contract):
    """Validate structured cryptographic contract metadata attached to L/C nodes."""
    fields(
        contract,
        "model assumptions security_notion bound_type",
        "target_bits vacuous_checked parameter_regime tightness_loss_bits notes",
    )
    model = string(contract["model"], "crypto_contract.model")
    require(model in SECURITY_MODELS, f"未知安全模型 {model}，可选 {list(SECURITY_MODELS)}")
    assumptions = strings(contract["assumptions"], "crypto_contract.assumptions")
    notion = string(contract["security_notion"], "crypto_contract.security_notion")
    btype = string(contract["bound_type"], "crypto_contract.bound_type")
    require(btype in BOUND_TYPES, f"未知安全界类别 {btype}，可选 {list(BOUND_TYPES)}")
    out = {
        "model": model,
        "assumptions": assumptions,
        "security_notion": notion,
        "bound_type": btype,
    }
    if "target_bits" in contract:
        out["target_bits"] = _pos_float(contract["target_bits"], "crypto_contract.target_bits")
    if "vacuous_checked" in contract:
        require(type(contract["vacuous_checked"]) is bool, "vacuous_checked 须为布尔值")
        out["vacuous_checked"] = contract["vacuous_checked"]
    if btype == "concrete":
        require(
            out.get("vacuous_checked") is True,
            "具体安全界（bound_type='concrete'）须完成非平凡性检验（vacuous_checked=true）",
        )
    if "parameter_regime" in contract:
        out["parameter_regime"] = string(contract["parameter_regime"], "crypto_contract.parameter_regime")
    if "tightness_loss_bits" in contract:
        out["tightness_loss_bits"] = _nonneg_float(
            contract["tightness_loss_bits"], "crypto_contract.tightness_loss_bits"
        )
    if "notes" in contract:
        out["notes"] = string(contract["notes"], "crypto_contract.notes")
    return out


def check_contract_compatibility(parent_contract, dep_contracts):
    """Deterministic 0-token check preventing silent model downgrade or missing assumptions."""
    if not parent_contract:
        return []
    issues = []
    p_model = parent_contract["model"]
    p_assumptions = set(parent_contract["assumptions"])
    for dep_id, d_contract in dep_contracts:
        if not d_contract:
            continue
        d_model = d_contract["model"]
        # 1. Standard model cannot depend on idealized-oracle lemmas.
        if p_model == "standard" and d_model in IDEALIZED_MODELS:
            issues.append(
                f"模型静默降级：声称 standard 模型，但依赖的 {dep_id} 处于理想化模型 {d_model}"
            )
        # 2. QROM claims cannot blindly reuse classical-only ROM lemmas without explicit QROM lifting.
        if p_model == "qrom" and d_model == "rom":
            issues.append(
                f"模型冲突：声称 qrom 安全，但依赖的 {dep_id} 仅在经典 rom 下证明（需 QROM 提升引理）"
            )
        # 3. Assumptions declared in dependency must be propagated unless explicitly discharged.
        missing = sorted(set(d_contract["assumptions"]) - p_assumptions)
        if missing:
            issues.append(
                f"假设漏报：依赖节点 {dep_id} 使用了假设 {missing}，未在当前契约 assumptions 中声明"
            )
    return issues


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
        f"缺少非空普通证据文件或包含链接 {name}", "E_EVIDENCE_MISSING", field="file", received=name,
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


def _two_adicity(n):
    if n <= 0:
        return 0
    k = 0
    while n % 2 == 0:
        n //= 2
        k += 1
    return k


def _log2_ratio(num, den):
    if num <= 0:
        return None
    return round(math.log2(num) - math.log2(den), 4)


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
