"""Novelty coverage paths, topic ranking, dependency impact, context distinctness, and venue policy checks."""

import re
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from .core import LAYERS, WEIGHTS, fields, identifier, require, string, strings
from .poly import bound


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
    while True:
        downstream = {k for k, v in nodes.items() if result.intersection(v["deps"])}
        if downstream <= result:
            return result
        result.update(downstream)


def distinct(reports, excluded=()):
    contexts = [r["context"] for r in reports]
    require(
        len(contexts) == len(set(contexts)) and not set(contexts).intersection(excluded),
        "审查者上下文重复或与作者重合", "E_REVIEW_INDEPENDENCE", field="context",
    )
    require(len({r["file"] for r in reports}) == len(reports), "不同审查须使用独立报告文件")


def venue_policy(v, now):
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
    require(v["kind"] in ("conference", "journal", "external", "target_draft", "internal"), "投稿类型无效")
    if v["kind"] == "internal":
        string(v["rules"].get("fallback"), "fallback")
        return
    if v["kind"] == "target_draft":
        require(v.get("page_scope", "all") in ("all", "body"), "页数口径不明")
        require(v.get("first_section", "Introduction") == "Introduction", "目标草稿首节须为 Introduction")
        from .venue_catalog import CATALOG
        from .venue_scoring import catalog
        version = v["rules"].get("ranking_version", 1)
        require(version in (1, 2), "推荐版本无效")
        target = (catalog() if version == 2 else CATALOG).get(v["identity"])
        require(target and v["class"] == target["template"], "须锁定目录目标及对应模板", "E_VENUE_TEMPLATE", field="policy.class")
        require(v["deadline"] == "next-cycle-tbd" and v["stage"] == "draft", "目标草稿须标记下一周期待核")
        require(v["anonymous"] == target["anonymous"] and v["pages"] <= target["pages"], "匿名或页限不符")
        require(v["sections"] and "Introduction" in v["sections"], "须指定目标章节")
        strings(v["rules"].get("pending"), "pending", 1)
        advice = advise_venue(v["rules"].get("evidence"), version)
        require(v["identity"] in advice["candidates"], "目标与贡献推荐不匹配")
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


def rank_venues(data, now):
    """Only score candidates that satisfy the hard constraints."""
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
            require(policy["kind"] not in ("internal", "target_draft"), "内部报告不参加外投排序")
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

def advise_venue(data, version=2):
    """Rank by explicit evidence, without interpreting free text as verified results."""
    from .venue_catalog import CATALOG
    fields(data, "theory pareto empirical formal domain", "claims" if version == 1 else
           "claims pages kind template anonymous audience policy_status weights formal_checked")
    domain = data["domain"]
    depth = data["theory"]
    empirical = data["empirical"]
    gain = data["pareto"]
    require(depth in ("incremental", "tight", "lower_bound", "new_reduction", "framework"), "理论类型无效")
    require(type(gain) in (int, float) and 0 <= gain <= 100, "Pareto 改进须为 0–100 百分比")
    require(empirical in ("math", "dp", "C", "AVX2", "hardware", "system"), "实证类型无效")
    require(data["formal"] in ("none", "Lean", "EasyCrypt", "ProVerif"), "形式验证类型无效")
    choices = {"public-key": "PKC", "symmetric": "FSE/ToSC", "foundations": "CRYPTO",
               "protocols": "ACNS", "implementation": "CT-RSA"}
    require(domain in choices, "研究领域无效")
    if version == 2:
        from .venue_scoring import score_venues
        require(type(data.get("formal_checked", False)) is bool, "形式验证状态无效")
        return score_venues(data)
    measured = empirical not in ("math", "dp")
    score = (2 if depth != "incremental" else 0) + (gain >= 10) + (data["formal"] != "none") + measured
    strong = score >= 3 or depth in ("lower_bound", "new_reduction", "framework")
    primary = choices[domain]
    if depth == "framework":
        primary = "Journal of Cryptology"
    elif domain == "implementation" and measured:
        primary = "CCS" if empirical == "system" else "CHES/TCHES"
    elif strong:
        primary = "ASIACRYPT"
    elif domain == "foundations":
        primary = "Designs, Codes and Cryptography"
    pool = {"public-key": ["PKC", "PQCrypto", "ASIACRYPT"], "symmetric": ["FSE/ToSC", "SAC", "EUROCRYPT"],
            "implementation": ["IEEE TIFS", "CT-RSA", "ACNS"], "protocols": ["ACNS", "PKC", "CRYPTO"],
            "foundations": ["Journal of Cryptology", "CRYPTO", "EUROCRYPT"]}[domain]
    alternatives = [name for name in pool if name != primary][:2]
    return dict(ok=True, grade="旗舰候选" if strong else "专题贡献", primary=primary,
                alternatives=alternatives, basis=data, candidates={k: CATALOG[k] for k in [primary]+alternatives},
                gaps=["核实原创性、归约紧致性和同口径优势"] + ([] if measured else ["缺少 C/AVX2 或硬件墙钟实测"]))
