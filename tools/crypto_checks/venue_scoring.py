"""Version 2 planning heuristics. No acceptance forecasts or live CFP inference."""
import json
from pathlib import Path
from .core import require, strings, identifier, unique

ROOT = Path(__file__).resolve().parents[2] / "venues"
WEIGHTS = dict(domain=25, innovation=25, theory=15, empirical=15, audience=10, length=5, policy=5)


def catalog():
    return json.loads((ROOT / "catalog-v2.json").read_text(encoding="utf8"), object_pairs_hook=unique)


def score_venues(data):
    profiles = catalog()
    domain, method = data["domain"], data["empirical"]
    depth = {"incremental":45, "tight":78, "lower_bound":96, "new_reduction":96, "framework":100}[data["theory"]]
    measured = method in ("C", "AVX2", "hardware", "system")
    gain = data["pareto"]
    novelty = min(100, depth + min(30, gain * (2 if domain == "implementation" else 1)))
    pages = data.get("pages")
    require("pages" not in data or type(pages) is int and pages > 0, "预计页数无效")
    require(data.get("kind", "any") in ("conference", "journal", "any"), "稿件类型无效")
    require(type(data.get("anonymous", True)) is bool, "匿名要求须为布尔值")
    for key in strings(data.get("claims", []), "claims"):
        identifier(key, "C")
    policies = data.get("policy_status", {})
    require(isinstance(policies, dict) and policies.keys() <= profiles.keys()
            and all(v in ("confirmed", "pending", "blocked") for v in policies.values()), "政策状态无效")
    audience = data.get("audience")
    require(audience is None or audience in profiles, "目标读者须指定目录中的会议或期刊")
    weights = data.get("weights", {})
    require(isinstance(weights, dict) and weights.keys() <= profiles.keys(), "权重中的目标无效")
    for w in weights.values():
        require(isinstance(w, dict) and w.keys() == WEIGHTS.keys() and
                all(type(v) is int and v >= 0 for v in w.values()) and sum(w.values()) == 100, "七维权重之和须为 100")
    ranked, excluded = {}, {}
    for name, info in profiles.items():
        group = info["group"]
        status = policies.get(name, "pending")
        why = []
        if domain not in info["domains"]:
            why.append("研究领域不符")
        if group == "system" and method != "system":
            why.append("缺端到端系统实测")
        if group == "implementation" and not measured:
            why.append("缺真实实现测量")
        if data.get("kind", "any") not in ("any", info["kind"]):
            why.append("稿件类型不符")
        if pages and pages > info["pages"]:
            why.append("超出规划页限")
        if data.get("template", info["template"]) != info["template"]:
            why.append("模板不符")
        if data.get("anonymous", info["anonymous"]) != info["anonymous"]:
            why.append("匿名要求冲突")
        if status == "blocked":
            why.append("政策冲突")
        if why:
            excluded[name] = why
            continue
        focus = info["domains"].index(domain)
        fit = 100 - 7*focus
        if group == "specialist" and len(info["domains"]) > 1:
            fit -= 7 * (len(info["domains"]) - 1)
        if method == "system" and group != "system":
            fit -= 20
        if group == "flagship":
            fit -= 5
        if data["theory"] == "framework" and group != "journal":
            fit -= 20
        formal = data["formal"] != "none" and data.get("formal_checked", False)
        empirical = 100 if measured else (45 if domain == "implementation" else 80)
        if measured and domain == "implementation" and group not in ("implementation", "system"):
            empirical = 65
        parts = dict(domain=fit, innovation=max(0,100-abs(novelty-info["innovation"])),
                     theory=max(0,100-abs(min(100,depth+5*formal)-info["depth"])),
                     empirical=empirical, audience=(100 if audience == name else 55 if audience else fit),
                     length=(100 if pages else 60), policy=(100 if status == "confirmed" else 40))
        w = weights.get(name, WEIGHTS)
        score = round(sum(parts[k]*w[k] for k in w)/100, 2)
        gaps = []
        if novelty < info["innovation"]:
            gaps.append("补充相对最接近工作的实质增量")
        if depth < info["depth"]:
            gaps.append("加强理论完整性与适用范围论证")
        if empirical < 70:
            gaps.append("补充同口径实测")
        ranked[name] = dict(score=score, parts=parts, weights=w, focus=info["focus"], gaps=gaps,
                            policy=status, pending=[] if status == "confirmed" else ["当届 CFP、模板、匿名和披露"])
    order = sorted(ranked, key=lambda name: -ranked[name]["score"])
    primary = order[0] if order else None
    others = order[1:]
    stretch = next((n for n in others if profiles[n]["innovation"] > profiles[primary]["innovation"]),
                   others[0] if others else None)
    safe = next((n for n in others if n != stretch and profiles[n]["innovation"] <= profiles[primary]["innovation"]), None)
    if not safe:
        safe = next((n for n in others if n != stretch), None)
    alternatives = [n for n in (stretch, safe) if n]
    for name, row in ranked.items():
        row["claims"] = data.get("claims", [])
        row["mismatches"] = [k for k, value in row["parts"].items() if value < 70]
    return dict(ok=bool(primary), version=2, primary=primary, alternatives=alternatives,
                roles=dict(primary=primary, stretch=stretch, fallback=safe),
                candidates={n:profiles[n] for n in [primary]+alternatives if n},
                grade="旗舰候选" if novelty >= 85 else "专题贡献", basis=data,
                gaps=ranked[primary]["gaps"] if primary else ["调整约束后重新评估"],
                ranked={k:ranked[k] for k in order}, excluded=excluded,
                scope="按声明证据计算的规划匹配分，非录用概率。政策状态需独立核实。")
