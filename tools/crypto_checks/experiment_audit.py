"""Declared comparison protocols and exact aggregate reproducibility checks."""
import json
import re
from fractions import Fraction
from statistics import mean, median

from .core import evidence, fields, require, string, unique
from .poly import valid_tolerance

PROTOCOL = "measurement repetitions warmup unit aggregation baseline_config metric"
SAMPLED = ("statistical", "wall_clock", "hardware")
TIME = ("ns", "us", "µs", "μs", "ms", "s")


def validate_protocol(exp):
    fields(exp, "script input output seed environment tolerance " + PROTOCOL, "mode")
    kind = exp["measurement"]
    require(kind in (*SAMPLED, "simulation", "deterministic"), "未知测量类型")
    sampled = kind in SAMPLED
    n = exp["repetitions"]
    require(type(n) is int and (3 <= n <= 100000 if sampled else n == 1), "重复次数无效")
    require(type(exp["warmup"]) is int and exp["warmup"] >= 0, "预热次数无效")
    require(exp["aggregation"] in (("mean", "median") if sampled else ("identity",)), "聚合口径不符")
    require(valid_tolerance(exp["tolerance"]), "容差无效")
    if sampled:
        require("mode" not in exp and isinstance(exp["tolerance"], str), "统计样本须用十进制字符串容差，不用逐项模式")
    elif exp["tolerance"] != 0:
        require(exp.get("mode") == "kv_numeric", "键值样本须使用 kv_numeric 或逐字节比较")
    unit = string(exp["unit"], "unit")
    if kind == "wall_clock":
        require(unit in TIME, "墙钟测量需时间单位")
    if kind in ("simulation", "deterministic"):
        require(unit not in TIME, "不能将模拟或确定性计数报告为实测耗时")
    string(exp["metric"], "metric")
    string(exp["baseline_config"], "baseline_config")
    env = exp["environment"]
    fields(env, "cpu compiler threads", "os device")
    for k in env.keys() - {"threads"}:
        string(env[k], k)
    require(type(env["threads"]) is int and env["threads"] > 0, "线程数无效")


def validate_config(exp, config):
    fields(config, "baseline candidate ablations")
    rows = config["ablations"]
    require(isinstance(rows, list), "ablations 须为数组")
    variants = [config["baseline"], *rows, config["candidate"]]
    names = []
    for row in variants:
        fields(row, "name controls parameters")
        name = string(row["name"], "name")
        require(re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_.-]*", name) and name not in names, "基线名称无效或重复")
        names.append(name)
        controls = row["controls"]
        require(isinstance(controls, dict) and controls and controls == variants[0]["controls"],
                "各基线控制条件不一致")
        for k in ("measurement", "unit", "metric", "environment", "repetitions", "warmup"):
            require(controls.get(k) == exp[k], f"基线 {k} 不一致")
        params = row["parameters"]
        require(isinstance(params, dict) and params and params.keys() == variants[0]["parameters"].keys(),
                "各基线参数集合不一致")
    for left, right in zip(variants, variants[1:]):
        changed = [k for k, v in left["parameters"].items() if v != right["parameters"][k]]
        require(len(changed) == 1, "相邻配置须恰好改变一个变量，请补中间消融")
    require(variants[0]["parameters"] != variants[-1]["parameters"], "候选与基线完全相同")
    return names


def summarize(data, exp, names):
    lines = data.splitlines()
    require(len(lines) == exp["repetitions"], "输出行数与预热后样本数不符")
    samples = {name: [] for name in names}
    for line in lines:
        seen = set()
        for token in line.decode("ascii").split():
            key, _, value = token.partition("=")
            require(key in samples and key not in seen and re.fullmatch(r"-?\d{1,80}(?:\.\d{1,80})?", value),
                    "样本指标重复、未知或数值非法")
            number = Fraction(value)
            require(exp["measurement"] not in ("wall_clock", "hardware") or number >= 0, "负测量值")
            samples[key].append(number)
            seen.add(key)
        require(seen == samples.keys(), "缺基线或消融样本")
    aggregate = mean if exp["aggregation"] == "mean" else median
    return {key: aggregate(vals) for key, vals in samples.items()}


def audit_experiment(root, exp):
    validate_protocol(exp)
    for k in ("baseline_config", "output"):
        evidence(root, exp[k])
    config = json.loads((root / exp["baseline_config"]).read_text(encoding="utf8"), object_pairs_hook=unique)
    names = validate_config(exp, config)
    values = summarize((root / exp["output"]).read_bytes(), exp, names)
    return dict(baseline=names[0], candidate=names[-1], aggregates={k: str(v) for k, v in values.items()})


def compare_samples(actual, expected, exp, names):
    reference = summarize(expected, exp, names)
    try:
        observed = summarize(actual, exp, names)
    except ValueError as exc:
        return dict(match=False, reason=str(exc))
    deltas = {k: abs(observed[k] - v) for k, v in reference.items()}
    return dict(match=all(v <= Fraction(exp["tolerance"]) for v in deltas.values()),
                mode=exp["aggregation"], repetitions=exp["repetitions"],
                deltas={k: str(v) for k, v in deltas.items()})
