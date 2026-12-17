"""Replayable research protocol. Transitions cannot run tools or contact a model."""

import re

from checks import (
    FINAL,
    REFEREES,
    affected,
    check_search,
    distinct,
    fields,
    identifier,
    novelty,
    numeric,
    venue_policy,
    submission_profile,
    rank_venues,
    valid_tolerance,
    rank,
    require,
    scope_spec,
    string,
    strings,
)

PHASE = {
    "discover": "发现",
    "choose": "待选择",
    "research": "研究",
    "writing": "写作",
    "review": "审稿",
    "ready": "待作者审核",
    "paused": "暂停",
    "ended": "终止",
}
DEAD_END_CATEGORIES = ("falsified", "method_failed", "insufficient_info")
ROUTE_POOL = ("A", "B", "C", "D")
SUBGOAL_STATUSES = ("open", "verified", "blocked", "superseded")
AUTONOMY_MODES = ("supervised", "autonomous")
ROLE_PROMPTS = {
    "significance": "prompts/discovery/significance-reviewer.md",
    "scout": "prompts/discovery/topic-scout.md",
    "summarizer": "prompts/research/summarizer.md",
    "researcher": "prompts/research/researcher.md",
    "experimenter": "prompts/research/experimenter.md",
    "proof": "prompts/verification/proof-verifier.md",
    "adversary": "prompts/verification/counterexample-reviewer.md",
    "cross": "prompts/verification/cross-reviewer.md",
    "ledger": "prompts/verification/ledger-auditor.md",
    "novelty": "prompts/discovery/novelty-reviewer.md",
    "advisor": "prompts/research/advisor.md",
    "lemma": "prompts/verification/proof-verifier.md",
    "venue": "prompts/writing/venue-analyst.md",
    "style": "prompts/writing/literature-style-analyst.md",
    "editor": "prompts/writing/academic-editor.md",
    "policy": "prompts/review/policy-reviewer.md",
    "outline": "prompts/writing/outline-designer.md",
    "outline_review": "prompts/review/outline-reviewer.md",
    "writer": "prompts/writing/writer.md",
    "referee": "prompts/review/referee.md",
    "auditor": "prompts/review/manuscript-auditor.md",
}


def default_config(mode="supervised"):
    if mode == "autonomous":
        return {"mode": "autonomous", "max_rounds": 12, "max_routes": 4, "max_revisions": 5}
    return {"mode": "supervised", "max_rounds": 3, "max_routes": 2, "max_revisions": 2}


def initial(name):
    return {
        "project": name,
        "phase": "discover",
        "scope": None,
        "config": default_config("supervised"),
        "batch": 1,
        "used": 0,
        "total": 0,
        "stalled": 0,
        "topics": [],
        "catalog": {},
        "selection": None,
        "questions": {},
        "directives": {"prover": [], "verifier": []},
        "subgoals": {},
        "active": None,
        "rounds": {},
        "nodes": {},
        "writing": None,
        "manuscript": None,
        "revisions": 0,
        "note": "",
        "pause": None,
        "final": None,
    }


def unresolved(s):
    return [
        key
        for key, q in s["questions"].items()
        if q["topic"] == s["selection"]["topic"] and not q.get("resolution")
    ]


def suspend(s, reason):
    require(s["phase"] not in ("paused", "ended"), "当前阶段不能暂停")
    s["pause"] = {"previous": s["phase"], "reason": reason}
    s["phase"] = "paused"


def candidate_routes(r):
    steps = r.get("steps", {})
    return [
        route for route in r["routes"] if (steps.get(f"{route}.draft") or {}).get("status") != "dead_end"
    ]


def cross_passed(steps, route):
    cross = steps.get("cross")
    if not cross:
        return False
    if "verdicts" in cross:
        return cross["verdicts"].get(route) is True
    return cross.get("pass") is True


def claim_authors(s, claim_ids):
    authors = set()
    for cid in claim_ids:
        node = s["nodes"].get(cid)
        if not node:
            continue
        r = s["rounds"].get(node.get("round"))
        if r:
            draft = r["steps"].get(node["route"] + ".draft")
            if draft:
                authors.add(draft["context"])
        for dep in node.get("deps", []):
            dep_node = s["nodes"].get(dep)
            if dep_node and dep_node.get("author"):
                authors.add(dep_node["author"])
    return authors


def evidence_authors(s, ids):
    return {s["nodes"][k]["author"] for k in _closure_deps(s, ids) if s["nodes"][k].get("author")}


def expected_steps(r):
    steps = r.get("steps", {})
    out = []
    has_candidate = False
    for route in r["routes"]:
        out.append(f"{route}.draft")
        draft = steps.get(f"{route}.draft")
        if draft and draft.get("status") == "dead_end":
            continue
        has_candidate = True
        out.extend((f"{route}.proof", f"{route}.adversary"))
    if has_candidate:
        out.append("cross")
    return out


def question(s, key, detail):
    require(
        re.fullmatch(r"Q\d+", string(key, "id")) and key not in s["questions"],
        "疑点需使用未登记的 Q 编号",
    )
    detail = string(detail, "detail")
    require(all(detail != q["detail"] for q in s["questions"].values()), "疑点已登记")
    s["questions"][key] = {
        "topic": s["selection"]["topic"],
        "detail": detail,
        "round": s["active"]["id"] if s["active"] else None,
    }


def valid(s, ids, kinds):
    for key in ids:
        identifier(key, kinds)
        require(key in s["nodes"] and not s["nodes"][key].get("withdrawn"), f"依赖无效或未登记 {key}")


def publish_node(s, key, deps, data):
    require(key not in s["nodes"], f"版本已使用 {key}")
    s["nodes"][key] = dict(data, deps=sorted(set(deps)))


def reviewed(report, seal):
    fields(report, "file context independent")
    require(report["independent"] is True, "需要独立审查")
    string(report["context"], "context")
    seal(report["file"])


def register(s, a, seal, *, replay=False):
    key = identifier(a.get("id"), "SLXCD")
    kind = key[0]
    extras = {
        "S": ("location", "kind"),
        "L": ("author verification", "from_round from_route component"),
        "X": ("author reproduction raw", "experiment"),
        "C": ("round route novelty performance", "numeric_assertions covers components"),
        "D": ("category summary reopen_if", "round route modes author verification"),
    }
    req_extra, opt_extra = extras[kind]
    fields(a, "op id deps file " + req_extra, opt_extra)
    deps = strings(a["deps"], "deps")
    valid(s, deps, "SLXCD")
    seal(a["file"])
    if kind == "S":
        string(a["location"], "location")
        require(a.get("kind", "public") in ("public", "draft", "review", "experiment"), "来源类别无效")
    elif kind in ("L", "X"):
        role = "verification" if kind == "L" else "reproduction"
        report = a[role]
        reviewed(report, seal)
        distinct([report], [string(a["author"], "author")])
        require(report["file"] != a["file"], "复核报告不能是原稿")
        if kind == "L" and "component" in a:
            part = a["component"]
            fields(part, "kind scope locator error")
            require(
                part["kind"]
                in ("definition", "lemma", "reduction", "parameters", "encoding", "implementation"),
                "证明组件类别无效",
            )
            for field in ("scope", "locator", "error"):
                string(part[field], field)
        if kind == "L":
            if "from_round" in a:
                src_round = s["rounds"].get(string(a["from_round"], "from_round"))
                require(src_round, "来源轮次不存在或尚未结算")
                if "from_route" in a:
                    require(
                        string(a["from_route"], "from_route") in src_round["routes"], "来源路线不匹配"
                    )
            else:
                require("from_route" not in a, "指定 from_route 须同时提供 from_round")
        if kind == "X":
            if "experiment" in a:
                exp = a["experiment"]
                fields(exp, "script input output seed environment tolerance")
                require(
                    exp["script"].endswith(".py") and valid_tolerance(exp["tolerance"]),
                    "仅支持 Python，容差须为非负十进制字符串或 0",
                )
                for field in ("script", "input", "output"):
                    seal(exp[field])
                for field in ("environment", "seed"):
                    string(exp[field], field)
            for path in strings(a["raw"], "raw", 1):
                require(path not in (a["file"], report["file"]), "原始数据不能是报告")
                seal(path)
    elif kind == "D":
        cat = string(a["category"], "category")
        require(cat in DEAD_END_CATEGORIES, f"无效失败类别 {cat}")
        string(a["summary"], "summary")
        string(a["reopen_if"], "reopen_if")
        if "modes" in a:
            strings(a["modes"], "modes", 1)
        if "round" in a:
            rid = string(a["round"], "round")
            ref_round = s["active"] if s["active"] and s["active"]["id"] == rid else s["rounds"].get(rid)
            require(ref_round, f"轮次不存在 {rid}")
            if "route" in a:
                require(string(a["route"], "route") in ref_round["routes"], "失败路线不匹配")
        else:
            require("route" not in a, "指定 route 须同时提供 round")
        if cat == "falsified" or "verification" in a or "author" in a:
            require("author" in a and "verification" in a, "已证伪命题须记录 author 与独立 verification")
            report = a["verification"]
            reviewed(report, seal)
            distinct([report], [string(a["author"], "author")])
            require(report["file"] != a["file"], "复核报告不能是原稿")
        a = dict(a, topic=(s["selection"] or {}).get("topic"))
    else:
        require(
            s["phase"] == "research" and not s["active"] and not unresolved(s),
            "先结算研究轮次并解除查新疑点",
        )
        r = s["rounds"].get(string(a["round"], "round"))
        route = string(a["route"], "route")
        require(
            r and not r["aborted"] and r["topic"] == s["selection"]["topic"] and route in r["routes"],
            "课题或路线不匹配",
        )
        steps = r["steps"]
        require(steps[route + ".draft"].get("status") != "dead_end", "死胡同路线不能登记主张")
        for label in (route + ".proof", route + ".adversary"):
            require(steps[label]["pass"] is True, f"复核未通过 {label}")
        require(cross_passed(steps, route), f"复核未通过 cross({route})")
        require(
            a["file"] == steps[route + ".draft"]["file"] and key == r["routes"][route],
            "主张或文件与所审版本不符",
        )
        audit = a["novelty"]
        require(
            novelty(audit, replay=replay)["eligible"] and audit["claim"] == key,
            "查新未放行或版本不符",
        )
        if not replay:
            require(
                audit.get("independent") is True and "context" in audit,
                "主张查新须记录独立审查上下文",
            )
            require(
                audit["context"] != steps[route + ".draft"]["context"],
                "查新审查者不能与草稿作者同一上下文",
            )
            require(
                audit["file"] != a["file"] and all(audit["file"] != v["file"] for v in steps.values()),
                "查新报告不能复用草稿或轮次步骤文件",
            )
        valid(s, audit["sources"], "S")
        seal(audit["file"])
        require(type(a["performance"]) is bool, "performance 须为布尔值")
        require(not a["performance"] or any(k.startswith("X") for k in deps), "性能主张缺少已复现的实验")
        deps = deps + audit["sources"]
        declared = steps[route + ".draft"].get("deps", [])
        require(set(declared) <= set(deps), "主张缺少草稿声明的依赖，请核查版本或重审")
        if "components" in a:
            parts = strings(a["components"], "components", 2)
            valid(s, parts, "LX")
            require(
                set(parts) <= set(deps)
                and all(k.startswith("X") or "component" in s["nodes"][k] for k in parts),
                "联合主张须绑定逐项验证的组件",
            )
        if "numeric_assertions" in a:
            expected = {k for k, v in s.get("assertions", {}).items() if v["claim"] == key}
            require(
                set(strings(a["numeric_assertions"], "numeric_assertions", 1)) == expected,
                "断言未登记或与主张版本不匹配",
            )
        for assertion in s.get("assertions", {}).values():
            if assertion["claim"] == key:
                require(
                    assertion["result"]["verdict"] == "pass"
                    and set(assertion["premises"]) <= set(_closure_deps(s, deps)),
                    "断言未通过或前提缺失",
                )
        a = dict(a, topic=r["topic"])
    publish_node(s, key, deps, a)


def step(s, a, seal):
    r = s["active"]
    require(r, "尚未签发轮次")
    label = string(a.get("step"), "step")
    steps = r["steps"]
    require(label in expected_steps(r) and label not in steps, "不属于本轮或已完成")
    draft = label.endswith(".draft")
    if draft:
        fields(a, "op step file context", "status deps")
        if "deps" in a:
            valid(s, strings(a["deps"], "deps", 1), "SLX")
        if "status" in a:
            require(a["status"] in ("candidate", "dead_end"), "draft status 限 candidate 或 dead_end")
    elif label == "cross":
        fields(a, "op step file context independent", "pass verdicts")
        require(("pass" in a) != ("verdicts" in a), "cross 须提供 pass 或 verdicts 之一")
    else:
        fields(a, "op step file context independent pass")
    context = string(a["context"], "context")
    seal(a["file"])
    require(all(a["file"] != v["file"] for v in steps.values()), "步骤文件不可复用")
    require(
        not any(a["file"] == v["file"] for old in s["rounds"].values() for v in old["steps"].values()),
        "请使用本轮独立的文件",
    )
    if draft:
        require(context not in [v["context"] for v in steps.values()], "研究上下文须独立")
    else:
        if label == "cross":
            require(len(steps) == len(expected_steps(r)) - 1, "先完成各路线")
            require(a["independent"] is True, "需要独立结论")
            if "pass" in a:
                require(type(a["pass"]) is bool, "pass 须为布尔值")
            else:
                verdicts = a["verdicts"]
                targets = set(candidate_routes(r))
                require(
                    isinstance(verdicts, dict)
                    and set(verdicts) == targets
                    and all(type(val) is bool for val in verdicts.values()),
                    "verdicts 须为全部候选路线给出布尔判定",
                )
        else:
            require(label[0] + ".draft" in steps, "先提交对应草稿")
            require(type(a["pass"]) is bool and a["independent"] is True, "需要独立结论")
        require(context not in [v["context"] for v in steps.values()], "需另一个独立上下文")
    steps[label] = a


def _merge_directives(current, additions, *, replace=False):
    items = strings(additions, "directives", 1)
    if replace:
        return list(items)
    merged = list(current)
    for item in items:
        if item not in merged:
            merged.append(item)
    return merged


def check_outline(sections, venue, *, state=None):
    policy = venue["policy"]
    require(
        isinstance(sections, list)
        and sections
        and sections[0]["title"] == policy.get("first_section", "Introduction"),
        "首节须为 Introduction",
    )
    claims = set()
    pages = 0
    for part in sections:
        details = "question definitions conclusion references evidence"
        fields(part, "title pages claims required rules", details)
        string(part["title"], "title")
        if state is not None and policy["kind"] != "internal":
            for field in ("question", "definitions", "conclusion"):
                string(part.get(field), field)
            refs = strings(part.get("references"), "references")
            valid(state, refs, "S")
            deps = strings(part.get("evidence"), "evidence")
            valid(state, deps, "SLCX")
            require(set(deps) <= set(_closure_deps(state, venue["claims"])), "章节证据超出主张依赖")
            for cid in part["claims"]:
                require(cid in deps, "贡献缺少对应证据")
        require(type(part["pages"]) is int and part["pages"] > 0, "页数预算无效")
        pages += part["pages"]
        require(
            type(part["required"]) is bool
            and set(strings(part["rules"], "rules", 1)) <= set(policy["rules"]),
            "章节规则无效",
        )
        require(
            state is None or set(strings(part["claims"], "claims")) <= set(venue["claims"]),
            "章节包含未核主张",
        )
        if part["required"]:
            claims.update(strings(part["claims"], "claims"))
    require(pages <= policy["pages"] and claims == set(venue["claims"]), "超页或主张遗漏")
    require(set(policy["sections"]) <= {p["title"] for p in sections}, "缺必需章节")


def outline_sources(outline):
    return sorted({k for part in outline.get("sections", []) for k in part.get("references", [])})


def goal_inputs(g):
    return g.get("depends_on", []) + ([g["replacement"]] if g.get("replacement") else [])


def check_cycles(goals):
    done = set()

    def visit(key, path):
        require(key not in path, f"子目标循环 {key}")
        if key in done:
            return
        for dep in goal_inputs(goals[key]):
            if dep.startswith("G"):
                visit(dep, path | {key})
        done.add(key)

    for key in goals:
        visit(key, set())


MISSING_COMMITMENT = "须明确给出覆盖完整选题承诺的主张，或补做独立价值评估"


def research_gate(s, claims, contract=4):
    errors = []
    topic = (s["selection"] or {}).get("topic")
    if not topic or not claims or s["active"] or unresolved(s):
        errors.append("需要当前主张、结算轮次并解除疑点")
    covered = set(_closure_deps(s, claims))
    for dep in covered:
        if dep.startswith("X") and not s["nodes"][dep].get("experiment"):
            errors.append(f"{dep} 缺少独立复跑入口")
        elif contract >= 3 and dep.startswith("X") and not s.get("reruns", {}).get(dep, {}).get("ok"):
            errors.append(f"{dep} 待授权复跑")
    for key in claims:
        node = s["nodes"].get(key, {})
        if (
            not key.startswith("C")
            or key not in covered
            or node.get("topic") != topic
            or not novelty(node["novelty"])["eligible"]
        ):
            errors.append(f"重新核验主张 {key}")
    selection = s["selection"] or {}
    if contract >= 4 and topic and not selection.get("core_goals"):
        if not any(
            selection["commitment"] in s["nodes"].get(cid, {}).get("covers", [])
            or selection["commitment"] in s.get("significance", {}).get(cid, {}).get("covers", [])
            for cid in claims
        ):
            errors.append(MISSING_COMMITMENT)
    for gid, title in selection.get("core_goals", {}).items():
        goal = s["subgoals"].get(gid, {})
        if goal.get("title") != title or not goal.get("required", True):
            errors.append(f"{gid} 未覆盖选题承诺")
    pending = [k for k, g in s["subgoals"].items() if g.get("required", True)]
    seen = set()
    while pending:
        key = pending.pop()
        if key in seen:
            continue
        seen.add(key)
        g = s["subgoals"][key]
        if contract >= 4 and g["status"] == "verified" and not g.get("locator"):
            errors.append(f"{key} 缺证据位置")
        if g["status"] == "superseded" and g.get("replacement"):
            pending.append(g["replacement"])
        elif g["status"] != "verified" or g.get("evidence") not in covered:
            errors.append(f"{key} 需要验证并由所选主张覆盖")
        for dep in g.get("depends_on", []):
            if dep.startswith("G"):
                pending.append(dep)
            elif dep not in covered:
                errors.append(f"{key} 缺少依赖 {dep}")
    return {"allowed": not errors, "blockers": errors, "goals": sorted(seen)}


def withdraw(s, key, reason):
    valid(s, [key], "SLXCMD")
    invalid = affected(s["nodes"], [key])
    for k in invalid:
        s["nodes"][k].setdefault("withdrawn", {"source": key, "reason": reason})
    for goal in s["subgoals"].values():
        if goal.get("status") == "verified" and goal.get("evidence") in invalid:
            goal["status"] = "open"
            goal["reopened_by"] = {"source": key, "reason": reason}
            goal.pop("evidence", None)
    if s["phase"] != "ended" and (
        (s["writing"] and invalid.intersection(s["writing"]["claims"])) or s["manuscript"] in invalid
    ):
        s.update(phase="research", writing=None, manuscript=None, final=None, pause=None)


def validate_rerun(s, key):
    require(s["phase"] in ("research", "writing", "review", "ready"), "当前阶段不能复跑实验")
    valid(s, [key], "X")
    require(s["nodes"][key].get("experiment"), "无有效实验入口")
    return s["nodes"][key]["experiment"]


def validate_proposal(packet, proposed):
    op = proposed.get("op")
    context = packet["context"]
    bindings = {
        "significance": ("significance", "target", context.get("target")),
        "outline_review": ("outline_review", "version", packet.get("outline_version")),
        "review": ("referee", "id", context.get("manuscript")),
        "finish": ("auditor", "id", context.get("manuscript")),
    }
    if op in bindings:
        role, field, expected = bindings[op]
        require(
            packet["role"] == role and expected and proposed.get(field) == expected,
            "复核提议与派发对象不符",
        )
        if op == "review":
            require(
                context.get("referee_role") and proposed.get("role") == context["referee_role"],
                "审稿提议与派发分工不符",
            )


def apply(s, a, seal, *, replay=False, now=None, contract=4, checking_archives=False):
    """Apply one event to a private state. Persist only after all checks pass."""
    require(isinstance(a, dict), "需要事件对象")
    op = string(a.get("op"), "op")
    phase = s["phase"]
    require(phase != "ended" or op == "withdraw", "项目已终止")

    def check(required="", optional="", phases=None):
        fields(a, "op " + required, optional)
        if phases:
            require(phase in phases.split(), f"{PHASE[phase]} 阶段不能执行 {op}")

    if not replay and op in ("begin", "subgoal", "issue", "assertion") and s.get("venue"):
        require(False, "已锁定投稿目标，研究变更前请先 retarget")
    if not replay and op in ("write", "manuscript", "finish", "outline", "outline_review", "preflight"):
        venue = s.get("venue")
        require(venue, "先锁定投稿目标")
        venue_policy(venue["policy"], now)
        if contract >= 4 and venue["policy"]["kind"] != "internal":
            require(venue.get("profile"), "外投目标须补齐政策后重新锁定")
        gate = research_gate(s, venue["claims"], contract)
        require(gate["allowed"], "、".join(gate["blockers"]))
    if not replay and op in ("reopen", "select", "retarget", "reselect"):
        for key in ("venue", "outline", "approval", "preflight"):
            s.pop(key, None)

    if op == "scope":
        check("domain user", "focus profiles constraints checklists references", "discover choose")
        payload = {k: v for k, v in a.items() if k != "op"}
        s["scope"] = scope_spec(payload)
        s.pop("current_map", None)
        if contract >= 4:
            s["scope_epoch"] = s.get("scope_epoch", 0) + 1
        valid(s, s["scope"].get("references", []), "S")
        s["topics"] = []
        s["phase"] = "discover"
    elif op == "research_map":
        check("version axes omitted file", "empty_reason", phases="discover choose")
        axes = strings(a["axes"], "axes")
        omitted = a["omitted"]
        require(
            isinstance(omitted, dict)
            and not set(axes).intersection(omitted)
            and set(axes) | set(omitted) == set(PERSPECTIVES),
            "研究地图须解释每个遗漏方向",
        )
        for value in omitted.values():
            string(value, "omitted")
        if not axes:
            string(a.get("empty_reason"), "empty_reason")
        version = string(a["version"], "version")
        maps = s.setdefault("research_maps", {})
        require(version not in maps, "地图已冻结")
        maps[version] = a
        s.update(current_map=version, topics=[], phase="discover")
        seal(a["file"])
    elif op == "topic_draft":
        check("id title file author perspective", "distinction", phases="discover choose")
        key = identifier(a["id"], "T")
        drafts = s.setdefault("drafts", {})
        require(key not in drafts and key not in s["catalog"], "题面已冻结")
        for field in ("title", "author", "perspective"):
            string(a[field], field)
        seal(a["file"])
        if contract >= 4:
            a = dict(a, scope_epoch=s.get("scope_epoch", 0))
            axis = a["perspective"]
            mapping = s.get("research_maps", {}).get(s.get("current_map"))
            require(axis in (mapping["axes"] if mapping else PERSPECTIVES), "选题视角超出当前地图")
            if mapping:
                a = dict(a, map_version=mapping["version"])
            if "distinction" in a:
                string(a["distinction"], "distinction")
        drafts[key] = a
    elif op == "significance":
        check("target report confidence", "covers", phases="discover choose research")
        key = identifier(a["target"], "TC")
        reviewed(a["report"], seal)
        require(a["confidence"] in ("low", "medium", "high"), "无效置信度")
        if key.startswith("T"):
            draft = s.get("drafts", {}).get(key)
            require(draft and draft["file"] != a["report"]["file"], "缺少独立题面")
            distinct([a["report"]], [draft["author"]])
        else:
            valid(s, [key], "C")
            node = s["nodes"][key]
            if contract >= 4:
                require(node["topic"] == s["selection"]["topic"], "跨课题评估")
                require(not s.get("venue"), "已锁定目标，重新评估前请改投或返回研究")
                if "covers" in a:
                    require(a["covers"] == [s["selection"]["commitment"]], "评估未覆盖原承诺")
            require(a["report"]["file"] not in (node["file"], node["novelty"]["file"]), "价值评估须独立")
            distinct([a["report"]], claim_authors(s, [key]) | {node["novelty"].get("context")})
        s.setdefault("significance", {})[key] = a
    elif op == "offer":
        check("topics", phases="discover choose")
        topics = rank(a["topics"], for_offer=not replay)
        for t in topics:
            if not replay:
                draft = s.get("drafts", {}).get(t["id"])
                value = s.get("significance", {}).get(t["id"])
                require(
                    draft and value and draft["title"] == t["title"] and draft["file"] == t["file"],
                    "请先冻结同版题面并独立评估价值",
                )
                if "audit" in t:
                    distinct([value["report"], t["audit"]], [draft["author"]])
            seal(t["file"])
            if "audit" in t:
                seal(t["audit"]["file"])
            if not replay:
                for path in t.get("paths", []):
                    valid(s, [path["source"]], "S")
            # Rank and inclusion are derived from the current pool, not identity.
            snapshot = {k: v for k, v in t.items() if k not in ("score", "excluded")}
            require(
                s["catalog"].setdefault(t["id"], snapshot) == snapshot,
                f"课题 {t['id']} 内容已冻结，修改请升版",
            )
        if contract >= 4:
            selected = [t["id"] for t in topics if not t["excluded"]]
            scan = discovery_coverage(s)
            for key in selected:
                require(
                    s["drafts"][key].get("scope_epoch", 0) == s.get("scope_epoch", 0), "选题范围已变"
                )
                if s.get("current_map"):
                    require(
                        s["drafts"][key].get("map_version") == s["current_map"], "旧批次题面须重新登记"
                    )
                if scan["duplicates"].get(key):
                    require(s["drafts"][key].get("distinction"), "同名候选须说明实质差异")
            s.setdefault("offers", []).append(dict(display=selected, coverage=scan))
        s["topics"] = topics
        s["phase"] = "choose" if any(not t["excluded"] for t in topics) else "discover"
    elif op == "select":
        check(
            "topic user commitment target",
            "question mode max_rounds max_routes max_revisions core_goals",
            "choose",
        )
        t = next((t for t in s["topics"] if t["id"] == a["topic"] and not t["excluded"]), None)
        require(t, "未推荐或已淘汰的课题")
        if not replay:
            if t["novelty"] == "clear":
                require(t.get("paths") and t.get("scope"), "旧课题请补查后重新提交新版本")
            for path in t.get("paths", []):
                src = path["source"]
                if src in s["nodes"]:
                    require(not s["nodes"][src].get("withdrawn"), f"课题依赖的来源已撤回 {src}")
        for f in ("user", "commitment", "target"):
            string(a[f], f)
        if "core_goals" in a:
            core = a["core_goals"]
            require(isinstance(core, dict) and core, "核心目标映射为空")
            for gid, title in core.items():
                require(re.fullmatch(r"G[0-9]+", gid), "核心目标编号无效")
                string(title, "title")
        mode = a.get("mode", "supervised")
        require(mode in AUTONOMY_MODES, f"无效运行模式 {mode}，可选 {list(AUTONOMY_MODES)}")
        cfg = default_config(mode)
        if "max_rounds" in a:
            mr = a["max_rounds"]
            require(type(mr) is int and 1 <= mr <= 50, "max_rounds 须为 1–50 的整数")
            cfg["max_rounds"] = mr
        if "max_routes" in a:
            mrt = a["max_routes"]
            require(
                type(mrt) is int and 1 <= mrt <= len(ROUTE_POOL),
                f"max_routes 须为 1–{len(ROUTE_POOL)} 的整数",
            )
            cfg["max_routes"] = mrt
        if "max_revisions" in a:
            mrv = a["max_revisions"]
            require(type(mrv) is int and 1 <= mrv <= 10, "max_revisions 须为 1–10 的整数")
            cfg["max_revisions"] = mrv
        s.update(phase="research", selection=a, config=cfg, stalled=0)
        if t["novelty"] == "unknown":
            qid = string(a.get("question"), "question")
            old = s["questions"].get(qid)
            if old:
                require(old["topic"] == t["id"] and old["detail"] == t["doubt"], "疑点编号已使用")
            else:
                question(s, qid, t["doubt"])
        else:
            require("question" not in a, "新疑点请单独登记")
        if any(s["questions"][q]["round"] for q in unresolved(s)):
            suspend(s, "原课题仍有未解决的已用额度疑点")
    elif op == "reselect":
        check("reason", phases="research paused writing review ready")
        require(not s["active"], "请结算或中止本轮")
        string(a["reason"], "reason")
        s.update(
            phase="discover",
            topics=[],
            selection=None,
            config=default_config("supervised"),
            directives={"prover": [], "verifier": []},
            subgoals={},
            pause=None,
            writing=None,
            manuscript=None,
            final=None,
            revisions=0,
        )
    elif op == "issue":
        check("id detail", phases="research")
        question(s, a["id"], a["detail"])
    elif op == "resolve":
        check("id file", "context independent paths scope sources", "research paused")
        key = string(a["id"], "id")
        require(s["selection"] and key in unresolved(s), "疑点不存在或已解除")
        seal(a["file"])
        if not replay or "context" in a or "independent" in a:
            require(a.get("independent") is True, "解除查新疑点需要独立复核")
            ctx = string(a.get("context"), "context")
            if not replay:
                topic_id = s["selection"]["topic"]
                rounds = [r for r in s["rounds"].values() if r["topic"] == topic_id]
                if s["active"] and s["active"]["topic"] == topic_id:
                    rounds.append(s["active"])
                draft_contexts = {
                    v["context"] for r in rounds for k, v in r["steps"].items() if k.endswith(".draft")
                }
                draft_files = {
                    v["file"] for r in rounds for k, v in r["steps"].items() if k.endswith(".draft")
                }
                require(ctx not in draft_contexts, "解除疑点须由独立于草稿作者的上下文完成")
                require(a["file"] not in draft_files, "解除疑点报告不能复用草稿文件")
        if "sources" in a:
            valid(s, strings(a["sources"], "sources", 1), "S")
        if "paths" in a or "scope" in a:
            require("paths" in a and "scope" in a, "结构化解除记录须同时提供 paths 和 scope")
            check_search(a, "clear", a.get("sources"))
        s["questions"][key]["resolution"] = a["file"]
    elif op == "task":
        check("task_id status input_digest", "request context attempt receipt reason resources")
        key = string(a["task_id"], "task_id")
        tasks = s.setdefault("tasks", {})
        status = a["status"]
        current = tasks.get(key)
        if not current:
            require(status == "planned", "缺计划")
            request = a["request"]
            fields(request, "role", "round_id route target referee_role premises")
            require(request["role"] in ROLE_PROMPTS, "角色无效")
            require(type(a["attempt"]) is int and a["attempt"] > 0, "无效尝试号")
            string(a["context"], "context")
            require(
                not any(
                    item["input_digest"] == a["input_digest"]
                    and (item["attempt"] >= a["attempt"] or item["status"] not in ("failed", "invalid"))
                    for item in tasks.values()
                ),
                "任务重复",
            )
            if contract >= 3:
                require(not any(v["context"] == a["context"] for v in tasks.values()), "须使用新上下文")
                active = s.get("active") or {}
                tasks[key] = dict(
                    a,
                    topic=(s["selection"] or {}).get("topic"),
                    round_id=active.get("id"),
                    activity=active.get("activity", "unclassified"),
                )
            else:
                tasks[key] = dict(a)
        else:
            require(current["input_digest"] == a["input_digest"], "任务输入已变化")
            stages = ["planned", "dispatched", "running", "returned", "validated", "committed"]
            require(current["status"] in stages[:-1], "任务已关闭")
            if status in ("failed", "invalid"):
                current["reason"] = string(a.get("reason"), "reason")
            else:
                require(status == stages[stages.index(current["status"]) + 1], "任务阶段错误")
            if status == "returned":
                receipt = a["receipt"]
                fields(
                    receipt,
                    "context verdict evidence_files limitations proposed_events",
                    "seconds tokens task_id target input_digest cached_tokens reasoning_tokens",
                )
                require(receipt["context"] == current["context"], "上下文冲突")
                string(receipt["verdict"], "verdict")
                require(isinstance(receipt["proposed_events"], list), "提议必须是事件列表")
                if contract >= 3:
                    require(
                        all(
                            isinstance(e, dict) and e.get("op") not in ("task", "rerun")
                            for e in receipt["proposed_events"]
                        ),
                        "回执不能嵌套调度或脚本",
                    )
                    require(isinstance(receipt["limitations"], list), "限制须为列表")
                    for field in ("seconds", "tokens", "cached_tokens", "reasoning_tokens"):
                        if field in receipt:
                            require(
                                type(receipt[field]) is int and receipt[field] >= 0, "用量须为非负整数"
                            )
                for path in strings(receipt["evidence_files"], "evidence_files", 1):
                    seal(path)
                current["receipt"] = receipt
            if contract >= 4 and status == "dispatched":
                current["dispatched"] = True
            current["status"] = status
    elif op == "begin":
        check("routes", "diagnosis test briefs activity", "research")
        max_rounds = s["config"]["max_rounds"]
        max_routes = s["config"]["max_routes"]
        require(not s["active"] and s["used"] < max_rounds, "本轮未结束或本批额度已满")
        routes = a["routes"]
        allowed_sets = {frozenset(ROUTE_POOL[:k]) for k in range(1, max_routes + 1)}
        require(
            isinstance(routes, dict) and frozenset(routes) in allowed_sets,
            f"路线须为 A..{ROUTE_POOL[max_routes - 1]} 的非空前缀",
        )
        briefs = {}
        if "briefs" in a:
            raw_briefs = a["briefs"]
            require(
                isinstance(raw_briefs, dict) and raw_briefs and set(raw_briefs) <= set(routes),
                "briefs 须为当前轮次路线的非空子集映射",
            )
            seen_briefs = set()
            for rt, bfile in raw_briefs.items():
                bf = string(bfile, f"briefs.{rt}")
                require(bf not in seen_briefs, f"不同路线不能共用同一简报文件 {bf}")
                seen_briefs.add(bf)
                seal(bf)
                briefs[rt] = bf
        seen_claims = set()
        used_claims = {cid for old in s["rounds"].values() for cid in old["routes"].values()}
        for key in routes.values():
            identifier(key, "C")
            require(key not in seen_claims, f"同轮路线主张版本重复 {key}")
            seen_claims.add(key)
            require(key not in s["nodes"], "主张版本已登记")
            if not replay:
                require(key not in used_claims, f"主张版本已在历史轮次使用，请升版 {key}")
        if s["stalled"] >= 2:
            string(a.get("diagnosis"), "diagnosis")
            string(a.get("test"), "test")
        s["total"] += 1
        s["used"] += 1
        rid = f"R{s['total']:03d}"
        for key in unresolved(s):
            q = s["questions"][key]
            require(q["round"] is None, f"{key} 已用一轮")
            q["round"] = rid
        active = {"id": rid, "topic": s["selection"]["topic"], "routes": routes, "steps": {}}
        if briefs:
            active["briefs"] = briefs
        if "activity" in a:
            require(a["activity"] in ("explore", "proof", "repair", "recheck"), "未知活动")
            active["activity"] = a["activity"]
            if contract >= 3 and a["activity"] == "repair":
                for route in routes:
                    previous = [
                        r
                        for r in s["rounds"].values()
                        if r["topic"] == active["topic"]
                        and route in r["routes"]
                        and r.get("activity") == "repair"
                    ]
                    require(len(previous) < 2, "该路线两次局部修复已用完，须重新评估路线")
        s["active"] = active
    elif op == "step":
        require(phase == "research", "当前不能推进")
        step(s, a, seal)
    elif op in ("close", "abort"):
        if op == "close":
            check(
                "file progress",
                "failure_modes prover_directives verifier_directives",
                "research",
            )
        else:
            check("file reason", phases="research")
        r = s["active"]
        require(r, "没有待结算的轮次")
        if op == "close":
            require(set(r["steps"]) == set(expected_steps(r)), "本轮仍有未完成步骤")
            require(type(a["progress"]) is bool, "progress 须为布尔值")
            if "failure_modes" in a:
                r["failure_modes"] = strings(a["failure_modes"], "failure_modes", 1)
            if "prover_directives" in a:
                s["directives"]["prover"] = _merge_directives(
                    s["directives"]["prover"], a["prover_directives"]
                )
            if "verifier_directives" in a:
                s["directives"]["verifier"] = _merge_directives(
                    s["directives"]["verifier"], a["verifier_directives"]
                )
        else:
            string(a["reason"], "reason")
        seal(a["file"])
        r.update(summary=a["file"], aborted=op == "abort")
        s["rounds"][r["id"]] = r
        s.update(active=None, stalled=0 if a.get("progress") else s["stalled"] + 1)
        if unresolved(s):
            suspend(s, "疑点已用完一轮，须补充材料后解除")
    elif op == "adapt":
        check("", "prover verifier replace file", "research paused")
        require("prover" in a or "verifier" in a, "adapt 至少须提供 prover 或 verifier 指令之一")
        rep = a.get("replace", False)
        require(type(rep) is bool, "replace 须为布尔值")
        if "file" in a:
            seal(a["file"])
        if "prover" in a:
            s["directives"]["prover"] = _merge_directives(
                s["directives"]["prover"], a["prover"], replace=rep
            )
        if "verifier" in a:
            s["directives"]["verifier"] = _merge_directives(
                s["directives"]["verifier"], a["verifier"], replace=rep
            )
    elif op == "subgoal":
        check(
            "id title status",
            "parent depends_on evidence note required exclusion limitation replacement locator verification_kind",
            "research paused",
        )
        gid = string(a["id"], "id")
        require(re.fullmatch(r"G\d+", gid), "子目标编号须形如 G01")
        title = string(a["title"], "title")
        status = string(a["status"], "status")
        require(status in SUBGOAL_STATUSES, f"无效子目标状态 {status}，可选 {list(SUBGOAL_STATUSES)}")
        goal = {"id": gid, "title": title, "status": status}
        if "parent" in a:
            parent = string(a["parent"], "parent")
            require(parent != gid and parent in s["subgoals"], f"父子目标不存在或自指 {parent}")
            cur = parent
            while cur:
                require(cur != gid, f"子目标层级存在循环 {gid}")
                cur = s["subgoals"].get(cur, {}).get("parent")
            goal["parent"] = parent
        if "depends_on" in a:
            deps = strings(a["depends_on"], "depends_on", 1)
            for dep in deps:
                if re.fullmatch(r"G\d+", dep):
                    require(dep != gid and dep in s["subgoals"], f"依赖子目标不存在或自指 {dep}")
                else:
                    valid(s, [dep], "SLXCD")
            goal["depends_on"] = deps
        if status == "verified":
            ev = string(a.get("evidence"), "evidence")
            valid(s, [ev], "S" if a.get("verification_kind") == "literature" else "LCX")
            if contract >= 3:
                string(a.get("locator"), "locator")
            goal["evidence"] = ev
        elif "evidence" in a:
            ev = string(a["evidence"], "evidence")
            valid(s, [ev], "SLXCD")
            goal["evidence"] = ev
        if "note" in a:
            goal["note"] = string(a["note"], "note")
        if not replay:
            old = s["subgoals"].get(gid)
            required = a.get("required", True)
            require(type(required) is bool, "required 须为布尔值")
            core = (s["selection"] or {}).get("core_goals", {})
            if gid in core:
                require(required and core[gid] == title, "核心承诺不可改名或排除")
            if old:
                require(old["title"] == title, "不同目标请使用新编号")
                if "depends_on" not in a and "depends_on" in old:
                    goal["depends_on"] = old["depends_on"]
                require(required or not old.get("required", True), "不得降级必需项")
            goal["required"] = required
            if not required:
                for field in ("exclusion", "limitation"):
                    goal[field] = string(a.get(field), field)
            if contract >= 4 and old:
                for dep in old.get("depends_on", []):
                    if dep.startswith("G") or not s["nodes"][dep].get("withdrawn"):
                        require(dep in goal.get("depends_on", []), "不能静默删除有效前提")
            if status == "verified":
                goal["locator"] = string(a.get("locator", "全文"), "locator")
                kind = a.get(
                    "verification_kind", "implementation" if ev.startswith("X") else "mathematical"
                )
                require(
                    kind in ("literature", "mathematical", "numeric", "implementation"), "验证类别不明"
                )
                goal["verification_kind"] = kind
            if status == "superseded":
                other = string(a.get("replacement"), "replacement")
                replacement = s["subgoals"].get(other)
                require(
                    replacement and replacement["title"] == title and replacement.get("required", True),
                    "替代项必须同范围且必需",
                )
                goal["replacement"] = other
            check_cycles(dict(s["subgoals"], **{gid: goal}))
        s["subgoals"][gid] = goal
    elif op == "new-batch":
        check("user", phases="research")
        string(a["user"], "user")
        require(s["used"] >= s["config"]["max_rounds"] and not s["active"], "原批次尚未完成")
        s.update(used=0, batch=s["batch"] + 1)
    elif op == "assertion":
        check("id claim formula premises", phases="research")
        cid = identifier(a["claim"], "C")
        require(cid not in s["nodes"], "已登记主张请升版")
        valid(s, strings(a["premises"], "premises"), "LS")
        if contract >= 3:
            require(
                any(
                    cid in r["routes"].values() and r["topic"] == s["selection"]["topic"]
                    for r in [*s["rounds"].values(), s["active"]]
                    if r
                ),
                "断言须绑定本题已分配的主张版本",
            )
            require(a["premises"], "须登记数值断言的依据")
        ledger = s.setdefault("assertions", {})
        key = string(a["id"], "id")
        require(key not in ledger, "断言编号重复")
        ledger[key] = dict(a, result=numeric(a["formula"]))
    elif op == "register":
        kind = identifier(a.get("id"), "SLXCD")[0]
        if kind in ("S", "D"):
            require(
                phase in ("discover", "choose", "research", "paused"),
                f"当前阶段不能登记 {kind}",
            )
        else:
            require(phase in ("research", "paused"), "须处于研究或补证阶段")
        if contract >= 4 and kind == "C" and "covers" in a:
            require(a["covers"] == [s["selection"]["commitment"]], "承诺文本与选题不符")
        register(s, a, seal, replay=replay)
    elif op == "rerun":
        check("id result script_digest", phases="research writing review ready")
        key = identifier(a["id"], "X")
        validate_rerun(s, key)
        require(a["result"]["id"] == key, "实验版本错误")
        s.setdefault("reruns", {})[key] = a["result"]
        if not a["result"]["ok"]:
            apply(
                s, dict(op="withdraw", id=key, reason="授权复跑失败"), seal, now=now, contract=contract
            )
    elif op == "withdraw":
        check("id reason")
        if contract >= 3 and a["id"] in _closure_deps(
            s, s.get("preflight", {}).get("supplementary_evidence", [])
        ):
            s.pop("preflight", None)
        background = outline_sources(s.get("outline", {})) if contract >= 4 else []
        had_writing = bool(s["writing"])
        withdraw(s, a["id"], string(a["reason"], "reason"))
        if any(s["nodes"][k].get("withdrawn") for k in background):
            for field in ("outline", "approval", "preflight"):
                s.pop(field, None)
            if s["writing"] and s["phase"] != "ended":
                s.update(phase="research", writing=None, manuscript=None, final=None, pause=None)
        if not replay:
            invalid = {k for k, v in s["nodes"].items() if v.get("withdrawn")}
            invalid.update(k for k, g in s["subgoals"].items() if g.get("reopened_by"))
            changed = True
            while changed:
                changed = False
                for gid, g in s["subgoals"].items():
                    if gid not in invalid and invalid.intersection(goal_inputs(g)):
                        invalid.add(gid)
                        changed = True
                        if g["status"] == "verified":
                            g.update(status="open", reopened_by=dict(source=a["id"], reason=a["reason"]))
                            g.pop("evidence", None)
        if (
            not replay
            and s.get("venue")
            and (
                (contract >= 3 and had_writing and not s["writing"])
                or not research_gate(s, s["venue"]["claims"], contract)["allowed"]
            )
        ):
            for key in ("venue", "outline", "approval", "preflight"):
                s.pop(key, None)
    elif op == "retarget":
        check("reason diff", phases="research writing review ready")
        string(a["reason"], "reason")
        seal(a["diff"])
        s.update(phase="research", writing=None, manuscript=None, final=None)
    elif op == "policy_refresh":
        check("id venue date report", phases="ready")
        require(
            s.get("venue") and a["venue"] == s["venue"]["version"] and a["id"] == s["manuscript"],
            "稿件或规则版本不符",
        )
        require(a["date"] == now[:10], "复核须在交付当天完成")
        venue_policy(s["venue"]["policy"], now)
        reviewed(a["report"], seal)
        node = s["nodes"][a["id"]]
        distinct([a["report"]], [node["author"], node["preflight"]["editor"], s["venue"]["author"]])
        require(a["report"]["file"] != s["final"]["policy_review"], "更新须保存新记录")
        s["policy_refresh"] = a
    elif op == "deadline_update":
        check("venue deadline source report date", phases="research writing review")
        current = s.get("venue")
        require(
            current and current["version"] == a["venue"] and current["policy"]["kind"] != "internal",
            "延期目标不匹配",
        )
        from datetime import datetime

        old = current["policy"]["deadline"]
        require(old != "rolling" and a["date"] == now[:10], "只允许当天核验的固定截止延期")
        policy = dict(current["policy"], deadline=a["deadline"])
        venue_policy(policy, now)
        require(
            datetime.fromisoformat(a["deadline"]) > datetime.fromisoformat(old), "非延期变化须 retarget"
        )
        reviewed(a["report"], seal)
        distinct([a["report"]], [current["author"]])
        require(a["source"] != a["report"]["file"], "复核须独立")
        seal(a["source"])
        s["venue"] = dict(
            current, policy=policy, extensions=current.get("extensions", []) + [dict(a, previous=old)]
        )
    elif op == "venue_lock":
        check(
            "version claims policy file template candidates author report",
            "comparison profile",
            phases="research",
        )
        require(not s.get("venue"), "请先 retarget")
        require(
            contract < 3 or len({a["report"]["file"], a["file"], a["template"], a["candidates"]}) == 4,
            "规则、模板、比较和独立报告须分开保存",
        )
        history = s.setdefault("venues", {})
        version = string(a["version"], "version")
        require(version not in history, "目标版本重复")
        gate = research_gate(s, strings(a["claims"], "claims", 1), contract)
        require(gate["allowed"], "、".join(gate["blockers"]))
        require(all(k in s.get("significance", {}) for k in a["claims"]), "主张尚未独立评估价值")
        venue_policy(a["policy"], now)
        if contract >= 4 and a["policy"]["kind"] != "internal":
            submission_profile(a["policy"], a.get("profile"), now)
        if contract >= 4 and a["policy"]["kind"] == "internal":
            require(
                a["policy"].get("first_section", "Introduction") == "Introduction",
                "内部稿首节须为 Introduction",
            )
        if contract >= 3 and history:
            prior = list(history.values())[-1]
            old_policy = prior["policy"]
            new_policy = a["policy"]
            changes = {
                k: dict(before=old_policy.get(k), after=new_policy.get(k))
                for k in sorted(old_policy.keys() | new_policy.keys())
                if old_policy.get(k) != new_policy.get(k)
            }
            if prior.get("profile") != a.get("profile"):
                changes["profile"] = dict(before=prior.get("profile"), after=a.get("profile"))
            if prior["template"] != a["template"]:
                changes["template"] = dict(before=prior["template"], after=a["template"])
            s.setdefault("policy_changes", {})[version] = dict(
                previous=prior["version"], changes=changes
            )
        if contract >= 3 and (a["policy"]["kind"] != "internal" or "comparison" in a):
            require("comparison" in a, "缺少候选比较")
            decision = rank_venues(a["comparison"], now)
            if a["policy"]["kind"] == "internal":
                require(not decision["primary"], "仍有可用外投目标")
            else:
                require(
                    decision["primary"] == a["policy"]["identity"]
                    and any(c["policy"] == a["policy"] for c in a["comparison"]["candidates"]),
                    "锁定目标与首选规则不一致",
                )
        reviewed(a["report"], seal)
        distinct([a["report"]], [string(a["author"], "author")])
        for field in ("file", "template", "candidates"):
            seal(a[field])
        history[version] = s["venue"] = a
    elif op == "outline":
        check("version venue file analysis notation author sections", phases="research")
        require(a["venue"] == venue["version"], "目标不匹配")
        versions = s.setdefault("outlines", {})
        version = string(a["version"], "version")
        require(version not in versions, "大纲版本重复")
        string(a["author"], "author")
        for field in ("file", "analysis", "notation"):
            seal(a[field])
        check_outline(a["sections"], venue, state=s if contract >= 3 else None)
        if contract >= 4:
            if venue["policy"]["kind"] != "internal":
                require(venue.get("profile"), "旧目标须 retarget 后补齐政策")
            require(set(venue["claims"]) <= set(a["sections"][0]["claims"]), "引言遗漏贡献编号")
            require(len({a["file"], a["analysis"], a["notation"]}) == 3, "大纲、范例分析和符号表须分开")
            for part in a["sections"]:
                valid(s, strings(part.get("references", []), "references"), "S")
        versions[version] = s["outline"] = a
        s.pop("approval", None)
    elif op == "outline_review":
        check("version report approved", phases="research")
        outline = s.get("outline")
        require(outline and a["version"] == outline["version"] and not s.get("approval"), "大纲不匹配")
        reviewed(a["report"], seal)
        distinct([a["report"]], [outline["author"]])
        require(a["report"]["file"] != outline["file"] and type(a["approved"]) is bool, "无效审查")
        if contract >= 4:
            require(
                a["report"]["file"] not in (outline["analysis"], outline["notation"]), "不能复用设计材料"
            )
        if a["approved"]:
            s["approval"] = a
        else:
            s.pop("outline")
    elif op == "write":
        check("claims target file", "venue outline", phases="research")
        if not replay:
            require(s.get("approval") and a.get("outline") == s["approval"]["version"], "大纲尚未批准")
            require(
                a.get("venue") == venue["version"]
                and a["claims"] == venue["claims"]
                and a["target"] == venue["policy"]["identity"]
                and a["file"] == venue["file"],
                "目标或主张版本不匹配",
            )
        require(not s["active"] and not unresolved(s), "研究未结算或有未决疑点")
        claims = strings(a["claims"], "claims", 1)
        valid(s, claims, "C")
        require(
            all(s["nodes"][k]["topic"] == s["selection"]["topic"] for k in claims),
            "主张不属于当前选题",
        )
        string(a["target"], "target")
        seal(a["file"])
        s.update(phase="writing", writing=a)
    elif op == "preflight":
        check(
            "id source author pdf log mapping editor visual checked",
            "supplementary_evidence title_page diagnostics edits policy_check public_links",
            phases="writing",
        )
        for dep in strings(a.get("supplementary_evidence", []), "supplementary_evidence"):
            valid(s, [dep], "X")
            require("experiment" in s["nodes"][dep], "补充实验缺复跑入口")
        if contract >= 3:
            for dep in _closure_deps(s, a.get("supplementary_evidence", [])):
                if dep.startswith("X"):
                    require(s.get("reruns", {}).get(dep, {}).get("ok"), f"{dep} 待授权复跑")
        if venue["policy"].get("title_page") or (contract >= 4 and "title_page" in a):
            title = string(a.get("title_page"), "title_page")
            require(title not in a["checked"] and title != a["mapping"], "标题页须独立保存")
            seal(title)
        if contract >= 3:
            edits = string(a.get("edits"), "edits")
            require(
                edits not in a["checked"] + [a["visual"]["file"], a["mapping"]]
                and a["editor"] != a["author"],
                "编辑者或记录不独立",
            )
            seal(edits)
            if venue["policy"]["kind"] != "internal":
                review = a.get("policy_check")
                fields(review, "file date venue")
                require(
                    review["venue"] == venue["version"] and review["date"] == now[:10],
                    "请复核当日政策与锁定版本",
                )
                seal(review["file"])
        reviewed(a["visual"], seal)
        distinct([a["visual"]], [string(a["editor"], "editor"), string(a["author"], "author")])
        for field in ("source", "pdf", "log", "mapping"):
            seal(a[field])
        for path in a["checked"]:
            seal(path)
        s["preflight"] = a
    elif op == "manuscript":
        check("id author pdf source", "supplementary_evidence", phases="writing")
        if not replay:
            pre = s.get("preflight")
            require(
                pre
                and all(
                    pre.get(k) == a.get(k)
                    for k in ("id", "source", "pdf", "author", "supplementary_evidence")
                ),
                "缺少匹配的预检",
            )
            if contract >= 3:
                require(pre.get("edits"), "旧预检须重新完成编辑检查")
                if venue["policy"]["kind"] != "internal":
                    require(pre.get("policy_check", {}).get("date") == now[:10], "跨日冻结请重新预检")
            a = dict(a, preflight=pre, venue=venue["version"], outline=s["outline"]["version"])
            s.pop("preflight")
        key = identifier(a["id"], "M")
        string(a["author"], "author")
        for f, suffix in (("pdf", ".pdf"), ("source", ".tex")):
            require(string(a[f], f).lower().endswith(suffix), f"缺少 {suffix}")
            require(not any(n.get(f) == a[f] for n in s["nodes"].values()), "稿件文件请按版本保存")
            seal(a[f])
        extra = list(strings(a.get("supplementary_evidence", []), "supplementary_evidence"))
        valid(s, extra, "X")
        for dep in extra:
            require("experiment" in s["nodes"][dep], "补充实验缺复跑入口")
        if contract >= 4 and not replay:
            extra += outline_sources(s["outline"])
        publish_node(s, key, s["writing"]["claims"] + extra, dict(a, reviews={}))
        s.update(phase="review", manuscript=key)
    elif op == "review":
        check("id role report cleared", "issues", phases="review")
        if not replay:
            issues = a.get("issues", [])
            require(isinstance(issues, list), "问题须为列表")
            seen = set()
            for issue in issues:
                fields(issue, "id location severity resolution")
                key = string(issue["id"], "id")
                require(
                    key not in seen and issue["severity"] in ("major", "minor"), "问题编号或严重性错误"
                )
                seen.add(key)
                string(issue["location"], "location")
                if issue["severity"] == "major" and a["cleared"]:
                    string(issue["resolution"], "resolution")
            require(a["cleared"] or issues, "未放行须标注问题编号")
        require(a["id"] == s["manuscript"], "审稿版本不符")
        node = s["nodes"][a["id"]]
        reviews = node["reviews"]
        role = a["role"]
        require(role in REFEREES and role not in reviews, "角色无效或已提交")
        require(type(a["cleared"]) is bool, "cleared 须为布尔值")
        reviewed(a["report"], seal)
        require(
            not any(
                old["report"]["file"] == a["report"]["file"]
                for n in s["nodes"].values()
                for old in n.get("reviews", {}).values()
            )
            and not any(
                n["audit"]["report"]["file"] == a["report"]["file"]
                for n in s["nodes"].values()
                if n.get("audit")
            ),
            "不得沿用其他稿件的审稿或审计报告",
        )
        excluded = {node["author"]} | (claim_authors(s, node["deps"]) if not replay else set())
        if contract >= 4 and not replay:
            excluded.update(evidence_authors(s, node["deps"]))
            for other in s["nodes"].values():
                excluded.update(
                    r["report"]["context"]
                    for r in other.get("reviews", {}).values()
                    if other is not node
                )
        if not replay:
            excluded.add(node["preflight"]["editor"])
            if contract >= 3:
                excluded.add(node["preflight"]["visual"]["context"])
        distinct([v["report"] for v in reviews.values()] + [a["report"]], excluded)
        if not replay:
            require(
                a["report"]["file"]
                not in node["preflight"]["checked"] + [node["preflight"]["visual"]["file"]],
                "审稿不能复用预检材料",
            )
        reviews[role] = a
    elif op == "finish":
        check(
            "id checks report",
            "assessment packages disclosure policy_review summary responses policy_date archive_check ai_record",
            phases="review",
        )
        if contract >= 4 and not replay and not checking_archives:
            receipt = a.get("archive_check", {})
            require(
                receipt.get("ok") is True
                and set(receipt.get("sha256", {})) == {"internal", "anonymous"},
                "缺少实际解压检查",
            )
        if contract >= 4 and not replay and venue["policy"]["kind"] != "internal":
            require(a.get("policy_date") == now[:10], "终审须当天复查政策")
            profile = venue.get("profile")
            require(profile, "旧外投目标须补齐新规则快照")
            ai = a.get("ai_record")
            fields(ai, "uses locator venue manuscript")
            require(
                ai["venue"] == venue["version"]
                and ai["manuscript"] == a["id"]
                and set(strings(ai["uses"], "uses")) == set(profile["ai_use"]),
                "披露记录与实际 AI 使用或版本不符",
            )
            string(ai["locator"], "locator")
            require(
                a["policy_review"] != s["nodes"][a["id"]]["preflight"]["policy_check"]["file"],
                "终审不得复用预检的政策记录",
            )
        if not replay:
            for field in ("disclosure", "policy_review", "summary", "responses"):
                seal(a[field])
            assessment = a["assessment"]
            fields(assessment, "technical novelty experiments formal risks")
            for field in ("technical", "novelty", "experiments", "formal"):
                string(assessment[field], field)
            strings(assessment["risks"], "risks")
            require(set(a["packages"]) == {"anonymous", "internal"}, "需要两包清单")
            a = dict(
                a,
                human_review="pending",
                eligibility="internal-only"
                if venue["policy"]["kind"] == "internal"
                else "pending-human-review",
            )
        require(a["id"] == s["manuscript"], "审计版本不符")
        node = s["nodes"][a["id"]]
        reviews = node["reviews"]
        require(
            set(reviews) == set(REFEREES[:3] if replay else REFEREES)
            and all(v["cleared"] for v in reviews.values()),
            "尚缺四份已关闭重大问题的独立审稿报告",
        )
        fields(a["checks"], " ".join(FINAL))
        require(all(v is True for v in a["checks"].values()), "交付检查尚未全部通过")
        reviewed(a["report"], seal)
        if not replay:
            used_files = {
                old["report"]["file"]
                for n in s["nodes"].values()
                for old in n.get("reviews", {}).values()
            }
            used_files.update(
                n["audit"]["report"]["file"] for n in s["nodes"].values() if n.get("audit")
            )
            require(a["report"]["file"] not in used_files, "不得沿用已有审稿或审计报告")
        excluded = {node["author"]} | (claim_authors(s, node["deps"]) if not replay else set())
        if not replay and contract >= 3:
            if contract >= 4:
                excluded.update(evidence_authors(s, node["deps"]))
            excluded.update([node["preflight"]["editor"], node["preflight"]["visual"]["context"]])
            require(
                len(
                    {a[k] for k in ("summary", "disclosure", "policy_review", "responses")}
                    | {a["report"]["file"]}
                )
                == 5,
                "终审材料不可复用同一文件",
            )
        distinct([v["report"] for v in reviews.values()] + [a["report"]], excluded)
        node["audit"] = a
        s.update(phase="ready", final=a)
    elif op == "revise":
        check("reason", phases="review")
        string(a["reason"], "reason")
        if not replay and contract >= 3:
            require(
                all(
                    review["cleared"]
                    for role, review in s["nodes"][s["manuscript"]]["reviews"].items()
                    if role in ("correctness", "novelty")
                ),
                "技术或覆盖问题须 reopen",
            )
        max_revisions = s["config"]["max_revisions"]
        require(
            s["revisions"] < max_revisions, f"{max_revisions} 次文字修订已用完，先暂停复盘或返回研究"
        )
        s.update(phase="writing", manuscript=None, revisions=s["revisions"] + 1)
    elif op == "reopen":
        check("reason", phases="writing review ready")
        string(a["reason"], "reason")
        s.update(phase="research", writing=None, manuscript=None, final=None)
    elif op == "pause":
        check("reason")
        suspend(s, string(a["reason"], "reason"))
    elif op == "resume":
        check(phases="paused")
        if not s["active"] and s["selection"]:
            require(not any(s["questions"][q]["round"] for q in unresolved(s)), "先解除已用额度的疑点")
        s.update(phase=s["pause"]["previous"], pause=None)
    elif op == "note":
        check("text")
        s["note"] = string(a["text"], "text")
    elif op == "end":
        check("reason")
        string(a["reason"], "reason")
        s.update(phase="ended", pause=None)
    else:
        raise ValueError(f"未知操作 {op}")


def public_source(s, key):
    return all(
        k.startswith("S") and s["nodes"][k].get("kind", "public") == "public"
        for k in _closure_deps(s, [key])
    )


def _active_nodes(s, kinds, topic=None):
    out = []
    for key in sorted(s["nodes"]):
        node = s["nodes"][key]
        if key[0] not in kinds or node.get("withdrawn"):
            continue
        if topic is not None and key[0] in ("C", "D") and node.get("topic") not in (None, topic):
            continue
        out.append((key, node))
    return out


def _topic_file(s, topic_id):
    if not topic_id:
        return None
    item = s["catalog"].get(topic_id) or s.get("drafts", {}).get(topic_id)
    if item:
        return item.get("file")
    found = next((t for t in s["topics"] if t["id"] == topic_id), None)
    return found["file"] if found else None


def _resolve_round(s, round_id=None):
    if round_id:
        if s["active"] and s["active"]["id"] == round_id:
            return s["active"]
        r = s["rounds"].get(round_id)
        require(r, f"轮次不存在 {round_id}")
        return r
    require(s["active"], "当前没有活跃轮次，请用 --round 指定历史轮次")
    return s["active"]


def _closure_deps(s, seeds):
    seen = set()
    stack = list(seeds)
    while stack:
        key = stack.pop()
        if key in seen:
            continue
        node = s["nodes"].get(key)
        if not node or node.get("withdrawn"):
            continue
        seen.add(key)
        stack.extend(node.get("deps", []))
    return sorted(seen)


def _sanitized_scope(scope):
    if not scope:
        return None
    return {
        k: scope[k] for k in ("domain", "focus", "profiles", "constraints", "checklists") if k in scope
    }


def _domain_guides(scope, role):
    profiles = (scope or {}).get("profiles") or []
    if role in ("scout", "significance"):
        guides = ["docs/topic-selection.md", "docs/novelty-review.md", "docs/domain-profiles.md"]
    elif role == "novelty":
        guides = ["docs/novelty-review.md", "docs/domain-profiles.md"]
    elif role in ("summarizer", "researcher", "experimenter", "proof", "adversary", "cross", "lemma"):
        guides = ["docs/cryptography-verification.md", "docs/domain-profiles.md"]
    elif role in ("venue", "outline", "outline_review", "writer", "referee", "auditor"):
        guides = ["docs/publication.md", "docs/cryptography-verification.md", "docs/domain-profiles.md"]
    else:
        guides = ["docs/research-rounds.md"]
    if "lattice" in profiles and role not in ("advisor", "ledger"):
        guides.append("docs/lattice-cryptography.md")
    return guides


def _recommended_tools(scope, role):
    profiles = (scope or {}).get("profiles") or []
    tools = []
    if role == "scout":
        tools.append("rank")
    elif role == "novelty":
        tools.extend(("novelty", "bound"))
    elif role in ("researcher", "experimenter", "proof", "adversary", "cross", "lemma", "referee"):
        tools.append("bound")
    elif role == "auditor":
        tools.extend(("audit-manuscript", "formal"))
    elif role == "writer":
        tools.extend(("audit-structure", "preflight-manuscript"))
    if role in ("researcher", "experimenter", "proof", "adversary", "cross", "lemma", "referee"):
        if "lattice" in profiles:
            tools.append("lattice")
        if not profiles or any(p != "lattice" for p in profiles):
            tools.append("crypto")
    if role in ("experimenter", "proof", "cross", "lemma") and (
        not profiles
        or any(p in ("foundations", "implementation", "zk", "mpc-protocols") for p in profiles)
    ):
        tools.append("formal")
    return tools


def _subgoals_view(s):
    return [dict(s["subgoals"][k]) for k in sorted(s["subgoals"])]


def build_pack(s, role, *, round_id=None, route=None, target=None, referee_role=None):
    """Build a sanitized, role-scoped task packet without leaking coordinator notes or hidden reviews."""
    require(role in ROLE_PROMPTS, f"不支持的角色 {role}，可选 {sorted(ROLE_PROMPTS)}")
    packet = {
        "role": role,
        "prompt": ROLE_PROMPTS[role],
        "project": s["project"],
        "phase": PHASE[s["phase"]],
        "scope": _sanitized_scope(s.get("scope")),
        "domain_guides": _domain_guides(s.get("scope"), role),
        "recommended_tools": _recommended_tools(s.get("scope"), role),
        "allowed_files": [],
        "forbidden": ["note"],
        "excluded_contexts": [],
        "context": {},
    }

    # Only roles with source access receive the user's reading list.
    if role in ("scout", "summarizer", "researcher", "proof", "adversary", "cross", "novelty"):
        refs = (s.get("scope") or {}).get("references", [])
        if refs:
            if role in ("scout", "novelty"):
                refs = [k for k in refs if public_source(s, k)]
            packet["scope"]["references"] = {
                k: s["nodes"][k]["file"] for k in refs if not s["nodes"][k].get("withdrawn")
            }
            if len(packet["scope"]["references"]) != len(refs):
                packet["scope"]["withdrawn_references"] = [
                    k for k in refs if s["nodes"][k].get("withdrawn")
                ]

    def add_file(path):
        if path and path not in packet["allowed_files"]:
            packet["allowed_files"].append(path)

    sel = s["selection"] or {}
    topic_id = sel.get("topic")

    if role == "significance":
        key = identifier(target, "TC")
        if key.startswith("T"):
            require(key in s.get("drafts", {}), "缺少题面")
            add_file(_topic_file(s, key))
            packet["excluded_contexts"] = [s["drafts"][key]["author"]]
        else:
            valid(s, [key], "C")
            for dep in _closure_deps(s, [key]):
                add_file(s["nodes"][dep]["file"])
            packet["excluded_contexts"] = sorted(claim_authors(s, [key]))
        packet["context"] = {"target": key, "commitment": sel.get("commitment")}
        return packet

    if role == "scout":
        if target:
            require(
                target
                in s.get("research_maps", {}).get(s.get("current_map"), {}).get("axes", PERSPECTIVES),
                "未知或已排除视角",
            )
            packet["perspective"] = target
        sources = []
        for key, node in _active_nodes(s, "S"):
            if not public_source(s, key):
                continue
            add_file(node["file"])
            sources.append({"id": key, "file": node["file"], "location": node["location"]})
        dead_ends = []
        for key, node in _active_nodes(s, "D"):
            add_file(node["file"])
            dead_ends.append(
                {
                    "id": key,
                    "category": node["category"],
                    "summary": node["summary"],
                    "reopen_if": node["reopen_if"],
                    "modes": node.get("modes", []),
                    "file": node["file"],
                }
            )
        packet["forbidden"].extend(["other_unfrozen_drafts", "author_self_assessment"])
        packet["context"] = {
            "sources": sources,
            "dead_ends": dead_ends,
            "previous_topics": sorted(s["catalog"]),
            "coverage": discovery_coverage(s),
        }
        return packet

    if role == "summarizer":
        require(topic_id, "尚未选定课题")
        add_file(_topic_file(s, topic_id))
        for _, node in _active_nodes(s, "SLX"):
            add_file(node.get("file"))
        dead_ends = []
        for key, node in _active_nodes(s, "D", topic=topic_id):
            add_file(node["file"])
            dead_ends.append(
                {
                    "id": key,
                    "category": node["category"],
                    "summary": node["summary"],
                    "reopen_if": node["reopen_if"],
                    "modes": node.get("modes", []),
                    "file": node["file"],
                }
            )
        past = [old for _, old in sorted(s["rounds"].items()) if old["topic"] == topic_id][-3:]
        rounds_view = []
        for old in past:
            add_file(old.get("summary"))
            rounds_view.append(
                {
                    "id": old["id"],
                    "routes": old["routes"],
                    "aborted": old.get("aborted", False),
                    "summary": old.get("summary"),
                    "failure_modes": old.get("failure_modes", []),
                }
            )
        packet["forbidden"].extend(
            [
                "sibling_route_current_round",
                "other_routes_unverified_drafts",
                "sibling_summarizer_briefs",
            ]
        )
        packet["context"] = {
            "topic": topic_id,
            "commitment": sel.get("commitment"),
            "target_venue": sel.get("target"),
            "route": route,
            "available_nodes": [k for k, _ in _active_nodes(s, "SLX")],
            "dead_ends": dead_ends,
            "recent_rounds": rounds_view,
            "subgoals": _subgoals_view(s),
            "prover_directives": list(s["directives"]["prover"]),
        }
        return packet

    if role == "researcher":
        r = _resolve_round(s, round_id)
        require(route in r["routes"], "researcher 须指定当前轮次的有效 --route")
        add_file(_topic_file(s, r["topic"]))
        brief_file = (r.get("briefs") or {}).get(route)
        if brief_file:
            add_file(brief_file)
        for _, node in _active_nodes(s, "SLX"):
            add_file(node.get("file"))
        dead_ends = []
        for key, node in _active_nodes(s, "D", topic=r["topic"]):
            add_file(node["file"])
            dead_ends.append(
                {
                    "id": key,
                    "category": node["category"],
                    "summary": node["summary"],
                    "reopen_if": node["reopen_if"],
                    "modes": node.get("modes", []),
                    "file": node["file"],
                }
            )
        past = [
            old
            for _, old in sorted(s["rounds"].items())
            if old["topic"] == r["topic"] and old["id"] != r["id"]
        ][-2:]
        packet["forbidden"].extend(
            [
                "sibling_route_current_round",
                "other_routes_unverified_drafts",
                "sibling_summarizer_briefs",
            ]
        )
        packet["excluded_contexts"] = sorted({v["context"] for v in r["steps"].values()})
        ctx = {
            "topic": r["topic"],
            "commitment": sel.get("commitment"),
            "target_venue": sel.get("target"),
            "round": r["id"],
            "route": route,
            "claim": r["routes"][route],
            "available_nodes": [k for k, _ in _active_nodes(s, "SLX")],
            "dead_ends": dead_ends,
            "subgoals": _subgoals_view(s),
            "prover_directives": list(s["directives"]["prover"]),
            "recent_failure_modes": [
                {"round": old["id"], "modes": old.get("failure_modes", [])}
                for old in past
                if old.get("failure_modes")
            ],
        }
        if brief_file:
            ctx["brief_file"] = brief_file
        packet["context"] = ctx
        return packet

    if role == "experimenter":
        require(topic_id, "尚未选定课题")
        add_file(_topic_file(s, topic_id))
        target_info = {}
        if route:
            r = _resolve_round(s, round_id)
            require(route in r["routes"], "experimenter 须指定有效 --route")
            draft = r["steps"].get(f"{route}.draft")
            if draft:
                add_file(draft["file"])
                target_info = {
                    "round": r["id"],
                    "route": route,
                    "claim": r["routes"][route],
                    "file": draft["file"],
                }
            else:
                target_info = {"round": r["id"], "route": route, "claim": r["routes"][route]}
        elif target:
            node = s["nodes"].get(target)
            if node and not node.get("withdrawn"):
                add_file(node.get("file"))
                for raw_path in node.get("raw", []):
                    add_file(raw_path)
                target_info = {"id": target, "file": node.get("file")}
                if node.get("author"):
                    packet["excluded_contexts"] = [node["author"]]
            else:
                add_file(string(target, "target"))
                target_info = {"file": target}
        for _, node in _active_nodes(s, "SLX"):
            add_file(node.get("file"))
        packet["context"] = {
            "topic": topic_id,
            "commitment": sel.get("commitment"),
            "target": target_info,
            "available_nodes": [k for k, _ in _active_nodes(s, "SLX")],
            "subgoals": _subgoals_view(s),
        }
        return packet

    def prioritize(drafts):
        seeds = {k for d in drafts for k in d.get("deps", [])}
        missing = sorted(k for k in seeds if s["nodes"][k].get("withdrawn"))
        packet["context"]["dependency_files"] = {
            k: s["nodes"][k]["file"]
            for k in _closure_deps(s, seeds)
            if k[0] in "SLX" and s["nodes"][k]["file"] in packet["allowed_files"]
        }
        require(not missing, f"必要依赖已撤回 {missing}")
        allowed = packet["context"]["dependency_files"]
        packet["context"]["allowed_deps"] = sorted(allowed)
        paths = {d["file"] for d in drafts} | set(allowed.values()) | {_topic_file(s, r["topic"])}
        packet["allowed_files"] = [path for path in packet["allowed_files"] if path in paths]
        if packet["scope"]:
            packet["scope"].pop("references", None)

    if role in ("proof", "adversary"):
        r = _resolve_round(s, round_id)
        require(route in r["routes"], f"{role} 须指定有效 --route")
        draft = r["steps"].get(f"{route}.draft")
        require(draft, f"路线 {route} 尚未提交草稿")
        add_file(draft["file"])
        add_file(_topic_file(s, r["topic"]))
        for _, node in _active_nodes(s, "SLX"):
            add_file(node.get("file"))
        packet["forbidden"].extend(
            ["sibling_route", "other_step_reviews", "cross_review", "author_confidence"]
        )
        packet["excluded_contexts"] = sorted({v["context"] for v in r["steps"].values()})
        packet["context"] = {
            "topic": r["topic"],
            "commitment": sel.get("commitment"),
            "round": r["id"],
            "route": route,
            "claim": r["routes"][route],
            "draft_file": draft["file"],
            "allowed_deps": [k for k, _ in _active_nodes(s, "SLX")],
            "verifier_directives": list(s["directives"]["verifier"]),
        }
        prioritize([draft])
        return packet

    if role == "cross":
        r = _resolve_round(s, round_id)
        candidates = {}
        dead_routes = []
        for rt in r["routes"]:
            draft = r["steps"].get(f"{rt}.draft")
            require(draft, f"路线 {rt} 尚未提交草稿")
            if draft.get("status") == "dead_end":
                dead_routes.append(rt)
            else:
                add_file(draft["file"])
                candidates[rt] = {"claim": r["routes"][rt], "file": draft["file"]}
        require(candidates, "本轮无候选路线，无需横向复核")
        add_file(_topic_file(s, r["topic"]))
        for _, node in _active_nodes(s, "SLX"):
            add_file(node.get("file"))
        packet["forbidden"].extend(
            ["single_draft_proof_reports", "adversary_reports", "author_confidence"]
        )
        packet["excluded_contexts"] = sorted({v["context"] for v in r["steps"].values()})
        packet["context"] = {
            "topic": r["topic"],
            "commitment": sel.get("commitment"),
            "round": r["id"],
            "candidate_drafts": candidates,
            "dead_end_routes": dead_routes,
            "allowed_deps": [k for k, _ in _active_nodes(s, "SLX")],
            "verifier_directives": list(s["directives"]["verifier"]),
        }
        prioritize([r["steps"][rt + ".draft"] for rt in candidates])
        return packet

    if role == "ledger":
        if round_id or s["active"]:
            r = _resolve_round(s, round_id)
        else:
            past = [old for _, old in sorted(s["rounds"].items()) if old["topic"] == topic_id]
            require(past, "尚无已执行轮次可供账本审计")
            r = past[-1]
        for v in r["steps"].values():
            add_file(v.get("file"))
        if r.get("summary"):
            add_file(r["summary"])
        for _, node in _active_nodes(s, "SLXD", topic=r["topic"]):
            add_file(node.get("file"))
        packet["context"] = {
            "topic": r["topic"],
            "round": r["id"],
            "routes": r["routes"],
            "steps": {
                k: {
                    "file": v.get("file"),
                    "status": v.get("status"),
                    "pass": v.get("pass"),
                    "verdicts": v.get("verdicts"),
                    "context": v.get("context"),
                }
                for k, v in r["steps"].items()
            },
            "existing_nodes": [k for k, _ in _active_nodes(s, "SLXCD", topic=r["topic"])],
            "subgoals": _subgoals_view(s),
        }
        return packet

    if role == "novelty":
        excluded = set()
        target_info = {}
        if route:
            r = _resolve_round(s, round_id)
            require(route in r["routes"], "无效 --route")
            require(not s["nodes"].get(r["routes"][route], {}).get("withdrawn"), "主张已撤回")
            draft = r["steps"].get(f"{route}.draft")
            require(draft, f"路线 {route} 尚未提交草稿")
            add_file(draft["file"])
            excluded.add(draft["context"])
            target_info = {
                "kind": "claim_draft",
                "id": r["routes"][route],
                "round": r["id"],
                "route": route,
                "file": draft["file"],
            }
        else:
            require(target, "novelty 须指定 --target（T/C 编号）或 --route")
            if target.startswith("T"):
                if target in s.get("drafts", {}):
                    excluded.add(s["drafts"][target]["author"])
                tfile = _topic_file(s, target)
                require(tfile, f"未找到课题 {target}")
                add_file(tfile)
                target_info = {"kind": "topic", "id": target, "file": tfile}
            else:
                identifier(target, "C")
                node = s["nodes"].get(target)
                require(not node or not node.get("withdrawn"), "主张已撤回")
                if node:
                    add_file(node["file"])
                    r = s["rounds"].get(node.get("round"))
                    if r:
                        draft = r["steps"].get(node["route"] + ".draft")
                        if draft:
                            excluded.add(draft["context"])
                    target_info = {"kind": "claim", "id": target, "file": node["file"]}
                else:
                    found = None
                    pool = ([s["active"]] if s["active"] else []) + list(s["rounds"].values())
                    for r in pool:
                        for rt, cid in r["routes"].items():
                            if cid == target and f"{rt}.draft" in r["steps"]:
                                found = (r, rt, r["steps"][f"{rt}.draft"])
                                break
                    require(found, f"未找到主张或草稿 {target}")
                    r, rt, draft = found
                    add_file(draft["file"])
                    excluded.add(draft["context"])
                    target_info = {
                        "kind": "claim_draft",
                        "id": target,
                        "round": r["id"],
                        "route": rt,
                        "file": draft["file"],
                    }
        sources = []
        for key, node in _active_nodes(s, "S"):
            if not public_source(s, key):
                continue
            add_file(node["file"])
            sources.append({"id": key, "file": node["file"], "location": node["location"]})
        packet["forbidden"].extend(
            ["topic_scores", "author_novelty_assessment", "step_reviews", "other_referee_reports"]
        )
        packet["excluded_contexts"] = sorted(excluded)
        packet["context"] = {"target": target_info, "sources": sources}
        return packet

    if role == "advisor":
        require(topic_id, "尚未选定课题")
        past = [old for _, old in sorted(s["rounds"].items()) if old["topic"] == topic_id][-3:]
        active = s["active"]
        if active and set(active["steps"]) == set(expected_steps(active)):
            # Only after technical review. No unfinished parallel drafts or coordinator notes.
            past.append(active)
            for item in active["steps"].values():
                add_file(item["file"])
            packet["excluded_contexts"] = sorted({v["context"] for v in active["steps"].values()})
        if not active:
            for _, node in _active_nodes(s, "C", topic=topic_id):
                add_file(node["file"])
        rounds_view = []
        for old in past:
            add_file(old.get("summary"))
            step_outcomes = {}
            for k, v in old["steps"].items():
                if k.endswith(".draft"):
                    step_outcomes[k] = v.get("status", "candidate")
                elif "verdicts" in v:
                    step_outcomes[k] = v["verdicts"]
                else:
                    step_outcomes[k] = v.get("pass")
            rounds_view.append(
                {
                    "id": old["id"],
                    "routes": old["routes"],
                    "aborted": old.get("aborted", False),
                    "summary": old.get("summary"),
                    "steps": step_outcomes,
                    "failure_modes": old.get("failure_modes", []),
                }
            )
        dead_ends = []
        for key, node in _active_nodes(s, "D", topic=topic_id):
            add_file(node["file"])
            dead_ends.append(
                {
                    "id": key,
                    "category": node["category"],
                    "summary": node["summary"],
                    "reopen_if": node["reopen_if"],
                    "modes": node.get("modes", []),
                }
            )
        cfg = s["config"]
        packet["context"] = {
            "topic": topic_id,
            "commitment": sel.get("commitment"),
            "config": dict(cfg),
            "budget": {
                "batch": s["batch"],
                "used": s["used"],
                "max_rounds": cfg["max_rounds"],
                "remaining": max(0, cfg["max_rounds"] - s["used"]),
                "total": s["total"],
                "stalled": s["stalled"],
            },
            "open_questions": unresolved(s),
            "recent_rounds": rounds_view,
            "dead_ends": dead_ends,
            "verified_nodes": [k for k, _ in _active_nodes(s, "LXC", topic=topic_id)],
            "subgoals": _subgoals_view(s),
            "directives": {
                "prover": list(s["directives"]["prover"]),
                "verifier": list(s["directives"]["verifier"]),
            },
        }
        return packet

    if role == "venue":
        require(topic_id, "尚未选定课题")
        claims = [k for k, _ in _active_nodes(s, "C", topic=topic_id)]
        require(claims, "尚无已登记的有效主张可供正式投稿定位")
        add_file(_topic_file(s, topic_id))
        dep_ids = _closure_deps(s, claims)
        for dep in dep_ids:
            add_file(s["nodes"][dep].get("file"))
        packet["context"] = {
            "topic": topic_id,
            "commitment": sel.get("commitment"),
            "provisional_target": sel.get("target"),
            "claims": claims,
            "active_deps": dep_ids,
        }
        return packet

    if role == "policy":
        require(topic_id and target, "请指定政策快照文件")
        add_file(target)
        packet["context"] = {"topic": topic_id, "constraints": sel["target"]}
        return packet

    if role in (
        "style",
        "editor",
        "writer",
        "outline",
        "outline_review",
        "referee",
        "auditor",
    ) and s.get("venue"):
        packet["policy"] = s["venue"]["policy"]
        if s["venue"].get("profile"):
            packet["profile"] = s["venue"]["profile"]
        for update in s["venue"].get("extensions", []):
            add_file(update["source"])
        packet["venue_version"] = s["venue"]["version"]
        if s.get("outline"):
            packet["outline_version"] = s["outline"]["version"]
        add_file(s["venue"]["file"])
        add_file(s["venue"]["template"])
        if s.get("outline"):
            for field in ("file", "analysis", "notation"):
                add_file(s["outline"][field])
            for key in outline_sources(s["outline"]):
                add_file(s["nodes"][key]["file"])
    if role == "editor":
        require(s["phase"] == "writing" and target and target.endswith(".tex"), "指定本版源码")
        add_file(target)
        packet["context"] = {
            "source": target,
            "claims": s["writing"]["claims"],
            "sections": s["outline"]["sections"],
        }
        return packet
    if role in ("style", "outline", "outline_review"):
        require(s.get("venue"), "需要锁定目标")
        packet["context"] = {"claims": s["venue"]["claims"], "venue": s["venue"]["version"]}
        for dep in _closure_deps(s, s["venue"]["claims"]):
            add_file(s["nodes"][dep]["file"])
        if role == "outline_review":
            require(s.get("outline"), "缺大纲")
            packet["excluded_contexts"] = [s["outline"]["author"]]
            packet["context"]["sections"] = s["outline"]["sections"]
        return packet

    if role == "writer":
        require(s["phase"] == "writing" and s.get("approval"), "请先批准大纲并进入写作")
        require(topic_id, "尚未选定课题")
        require(s["writing"], "请先通过 write 锁定主张与正式投稿目标")
        add_file(s["writing"]["file"])
        claims = s["writing"]["claims"]
        dep_ids = _closure_deps(s, claims)
        for dep in dep_ids:
            add_file(s["nodes"][dep].get("file"))
        prior_reviews = []
        # Dict insertion order follows event replay, unlike lexical manuscript IDs.
        previous = None
        if s["revisions"]:
            for mid, node in reversed(s["nodes"].items()):
                if mid.startswith("M"):
                    if (
                        not node.get("withdrawn")
                        and node.get("reviews")
                        and node.get("venue") == s["writing"].get("venue")
                        and {k for k in node["deps"] if k.startswith("C")} == set(claims)
                    ):
                        previous = {"id": mid, "source": node["source"]}
                        add_file(node["source"])
                    break
        for mid, mnode in _active_nodes(s, "M"):
            if set(mnode.get("deps", [])) & set(claims) and mnode.get("reviews"):
                for rrole, rev in sorted(mnode["reviews"].items()):
                    add_file(rev["report"]["file"])
                    prior_reviews.append(
                        {
                            "manuscript": mid,
                            "role": rrole,
                            "cleared": rev["cleared"],
                            "file": rev["report"]["file"],
                        }
                    )
        packet["context"] = {
            "topic": topic_id,
            "commitment": sel.get("commitment"),
            "target_venue": s["writing"]["target"],
            "venue_file": s["writing"]["file"],
            "claims": claims,
            "active_deps": dep_ids,
            "subgoals": _subgoals_view(s),
            "revisions_used": s["revisions"],
            "max_revisions": s["config"]["max_revisions"],
            "prior_reviews": prior_reviews,
            "revision_base": previous,
        }
        return packet

    if role in ("referee", "auditor"):
        mid = target or s["manuscript"]
        require(mid and mid in s["nodes"] and mid.startswith("M"), "缺少有效稿件版本")
        node = s["nodes"][mid]
        require(not node.get("withdrawn"), f"稿件已撤回 {mid}")
        add_file(node["pdf"])
        add_file(node["source"])
        if s["writing"]:
            add_file(s["writing"]["file"])
        dep_ids = _closure_deps(s, node["deps"])
        for dep in dep_ids:
            item = s["nodes"][dep]
            add_file(item.get("file"))
            if dep.startswith("X") and (role == "auditor" or referee_role == "correctness"):
                for path in item["raw"]:
                    add_file(path)
                for field in ("script", "input", "output"):
                    add_file(item.get("experiment", {}).get(field))
                add_file(item["reproduction"]["file"])
        excluded = (
            {node["author"]}
            | claim_authors(s, node["deps"])
            | evidence_authors(s, node["deps"])
            | {v["report"]["context"] for v in node.get("reviews", {}).values()}
        )
        for other in s["nodes"].values():
            excluded.update(r["report"]["context"] for r in other.get("reviews", {}).values())
        if "preflight" in node:
            excluded.add(node["preflight"]["editor"])
            excluded.add(node["preflight"]["visual"]["context"])
            for path in node["preflight"]["checked"]:
                if role == "auditor" or path.lower().endswith(
                    (".tex", ".bib", ".jpg", ".jpeg", ".png", ".pdf", ".cls", ".sty", ".bst")
                ):
                    add_file(path)
            if role == "auditor":
                add_file(node["preflight"]["mapping"])
                add_file(node["preflight"]["visual"]["file"])
        packet["excluded_contexts"] = sorted(excluded)
        if role == "referee":
            if referee_role is not None:
                require(referee_role in REFEREES, f"无效审稿角色 {referee_role}")
                require(referee_role not in node.get("reviews", {}), f"角色已提交审稿 {referee_role}")
            packet["forbidden"].extend(
                [
                    "other_referee_reports",
                    "previous_manuscript_reviews",
                    "final_audit_reports",
                    "author_self_assessment",
                ]
            )
            packet["context"] = {
                "manuscript": mid,
                "referee_role": referee_role,
                "target_venue": (s["writing"] or {}).get("target"),
                "claims": node["deps"],
                "active_deps": dep_ids,
            }
        else:
            for rev in node.get("reviews", {}).values():
                add_file(rev["report"]["file"])
            for _, dnode in _active_nodes(s, "D", topic=topic_id):
                add_file(dnode["file"])
            packet["context"] = {
                "manuscript": mid,
                "target_venue": (s["writing"] or {}).get("target"),
                "claims": node["deps"],
                "active_deps": dep_ids,
                "reviews_submitted": {
                    k: {"cleared": v["cleared"], "file": v["report"]["file"]}
                    for k, v in node.get("reviews", {}).items()
                },
                "required_checks": list(FINAL),
            }
        return packet

    # role == "lemma": isolated re-verification of a standalone lemma without parent draft bias.
    excluded = set()
    target_info = {}
    if target:
        if target in s["nodes"] and target.startswith("L"):
            lnode = s["nodes"][target]
            require(not lnode.get("withdrawn"), f"引理已撤回 {target}")
            add_file(lnode["file"])
            excluded.add(lnode["author"])
            excluded.add(lnode["verification"]["context"])
            target_info = {"id": target, "file": lnode["file"], "deps": lnode["deps"]}
        else:
            add_file(string(target, "target"))
            target_info = {"file": target}
    deps = _closure_deps(s, target_info.get("deps", []))
    for dep in deps:
        node = s["nodes"][dep]
        require(dep[0] in "SL" and node.get("kind", "public") == "public", f"禁用前提 {dep}")
        add_file(node["file"])
    packet["forbidden"].extend(["parent_draft_conclusion", "author_confidence", "other_step_reviews"])
    packet["excluded_contexts"] = sorted(excluded)
    packet["context"] = {
        "target": target_info,
        "allowed_deps": deps,
        "verifier_directives": list(s["directives"]["verifier"]),
    }
    return packet


PERSPECTIVES = ("problem", "construction", "theory", "engineering")


def discovery_coverage(s):
    import unicodedata

    version = s.get("current_map")
    mapping = s.get("research_maps", {}).get(version, {})
    axes = mapping.get("axes", PERSPECTIVES)
    covered, duplicates, seen = set(), {}, {}
    for key, draft in s.get("drafts", {}).items():
        if draft.get("scope_epoch", 0) != s.get("scope_epoch", 0):
            continue
        title = re.sub(r"[^\w]+", "", unicodedata.normalize("NFKC", draft["title"]).casefold())
        if draft.get("map_version") == version:
            covered.add(draft["perspective"])
            matches = [k for k in seen.get(title, []) if k.split("@")[0] != key.split("@")[0]]
            if matches:
                duplicates[key] = matches
        seen.setdefault(title, []).append(key)
    return dict(
        version=version,
        covered=sorted(covered),
        unexplored=[x for x in axes if x not in covered],
        omitted=mapping.get("omitted", {}),
        duplicates=duplicates,
    )


def task_usage(s):
    groups = {}
    seen = set()
    for task in s.get("tasks", {}).values():
        group = groups.setdefault(
            task.get("activity", "unclassified"),
            dict(
                tasks=0,
                retries=0,
                failed=0,
                receipts=0,
                tokens=None,
                seconds=None,
                tokens_reported=0,
                seconds_reported=0,
                cached_tokens=None,
                reasoning_tokens=None,
                cached_tokens_reported=0,
                reasoning_tokens_reported=0,
                dispatched=0,
                planned_input_bytes=0,
                repeated_input_bytes=0,
            ),
        )
        group["tasks"] += 1
        group["retries"] += int(task["attempt"] > 1)
        group["failed"] += int(task["status"] in ("failed", "invalid"))
        receipt = task.get("receipt", {})
        group["receipts"] += int(bool(receipt))
        group["dispatched"] += int(task.get("dispatched", False))
        for sha, size in task.get("resources", {}).items():
            group["planned_input_bytes"] += size
            if sha in seen:
                group["repeated_input_bytes"] += size
            seen.add(sha)
        for field in ("seconds", "tokens", "cached_tokens", "reasoning_tokens"):
            if type(receipt.get(field)) is int and receipt[field] >= 0:
                group[field] = (group[field] or 0) + receipt[field]
                group[field + "_reported"] += 1
    return groups


def policy_current(state, now):
    refresh = state.get("policy_refresh", {})
    return state["final"].get("policy_date") == now[:10] or (
        refresh.get("id") == state["manuscript"]
        and refresh.get("venue") == state["venue"]["version"]
        and refresh.get("date") == now[:10]
    )


def build_plan(s, now=None):
    plan = _build_plan(s)
    if s["phase"] in ("discover", "choose"):
        scan = discovery_coverage(s)
        plan["discovery"] = scan
        if s["phase"] == "choose":
            plan["display"] = [t["id"] for t in s["topics"] if not t["excluded"]]
        if s.get("current_map") and s["phase"] == "discover":
            mapping = s["research_maps"][s["current_map"]]
            plan["tasks"] = [
                t for t in plan["tasks"] if t["role"] != "scout" or t.get("target") in mapping["axes"]
            ]
            plan["tasks"].sort(key=lambda t: 0 if t.get("target") in scan["unexplored"] else 1)
            if not mapping["axes"]:
                plan.update(
                    stage="empty_map",
                    tasks=[],
                    reason=mapping["empty_reason"],
                    autonomous_continue=False,
                )
    if now and s.get("venue") and s["phase"] in ("research", "writing", "review", "ready"):
        try:
            venue_policy(s["venue"]["policy"], now)
        except ValueError as error:
            plan.update(
                stage="retarget",
                reason=str(error),
                tasks=[dict(role="coordinator", next_event="retarget")],
            )
    if (
        s.get("venue")
        and s["venue"]["policy"]["kind"] != "internal"
        and not s["venue"].get("profile")
        and s["phase"] in ("research", "writing", "review")
    ):
        plan.update(
            stage="retarget",
            reason="请重新核对投稿要求并补齐目标档案",
            tasks=[dict(role="coordinator", next_event="retarget")],
        )
    if (
        s.get("venue")
        and s["phase"] in ("research", "writing", "review")
        and plan["stage"] != "retarget"
    ):
        gate = research_gate(s, s["venue"]["claims"])
        if not gate["allowed"]:
            op = "reopen" if s["phase"] != "research" else "retarget"
            plan.update(
                stage=op,
                reason="、".join(gate["blockers"]),
                tasks=[dict(role="coordinator", next_event=op)],
            )
    if (
        now
        and plan["stage"] == "ready_for_human"
        and s.get("venue")
        and s["venue"]["policy"]["kind"] != "internal"
        and not policy_current(s, now)
    ):
        plan.update(
            stage="policy_refresh",
            reason="交付日复查政策",
            tasks=[dict(role="coordinator", next_event="policy_refresh")],
        )
    if now and plan["stage"] == "freeze":
        pre = s["preflight"]
        if not pre.get("edits") or (
            s["venue"]["policy"]["kind"] != "internal"
            and pre.get("policy_check", {}).get("date") != now[:10]
        ):
            plan.update(
                stage="preflight",
                reason="补编辑核验或跨日政策复核",
                tasks=[dict(role="coordinator", next_event="preflight")],
            )
    live = {
        k: v
        for k, v in s.get("tasks", {}).items()
        if v["status"] not in ("failed", "invalid", "committed")
    }
    if s.get("tasks"):
        plan["reported_usage"] = task_usage(s)
    if live:
        plan["resume"] = {
            k: dict(
                request=v["request"],
                input_digest=v["input_digest"],
                next_status={
                    "planned": "dispatched",
                    "dispatched": "running",
                    "running": "returned",
                    "returned": "validated",
                    "validated": "committed",
                }[v["status"]],
            )
            for k, v in live.items()
        }
        plan["pending_tasks"] = {k: v["status"] for k, v in live.items()}
        plan["tasks"] = [
            task
            for task in plan["tasks"]
            if not any(
                all(
                    task.get("round" if field == "round_id" else field) == value
                    for field, value in v["request"].items()
                )
                for v in live.values()
            )
        ]
    return plan


def _build_plan(s):
    """Return a deterministic, machine-readable autonomous dispatch plan for the current project state."""
    name = s["project"]
    phase = s["phase"]
    cfg = s["config"]
    mode = cfg["mode"]
    is_auto = mode == "autonomous"
    remaining = max(0, cfg["max_rounds"] - s["used"])

    def pack_cmd(role, **kwargs):
        cmd = f"python3 -B tools/harness.py pack {name} --role {role}"
        for flag, key in (
            ("--round", "round_id"),
            ("--route", "route"),
            ("--target", "target"),
            ("--referee-role", "referee_role"),
        ):
            if kwargs.get(key):
                cmd += f" {flag} {kwargs[key]}"
        return cmd

    base = {
        "project": name,
        "phase": PHASE[phase],
        "mode": mode,
        "config": dict(cfg),
        "budget": {
            "batch": s["batch"],
            "used": s["used"],
            "max_rounds": cfg["max_rounds"],
            "remaining": remaining,
            "total": s["total"],
            "stalled": s["stalled"],
            "revisions": s["revisions"],
            "max_revisions": cfg["max_revisions"],
        },
        "autonomous_continue": False,
        "human_input_required": False,
        "parallelizable": False,
        "stage": phase,
        "reason": "",
        "tasks": [],
    }

    if phase == "discover":
        if not s.get("scope"):
            base.update(
                stage="need_scope",
                human_input_required=True,
                reason="尚未登记研究方向 scope，请先确认用户研究方向后提交 scope 事件",
            )
            return base
        base.update(
            stage="discover_topics",
            autonomous_continue=True,
            reason="执行文献扫描与五层独立查新，生成候选课题后提交 offer 并停在用户选题",
            tasks=[
                *[
                    dict(
                        role="scout",
                        target=axis,
                        pack_cmd=pack_cmd("scout", target=axis),
                        next_event="register S / topic_draft",
                    )
                    for axis in ("problem", "construction", "theory", "engineering")
                ],
                {"role": "significance", "note": "按题面独立评估价值并登记 significance"},
                {"role": "novelty", "note": "对每个候选课题在独立上下文执行五层查新，再交回选题员排序"},
            ],
        )
        return base

    if phase == "choose":
        base.update(
            stage="await_topic_selection",
            human_input_required=True,
            autonomous_continue=False,
            reason="等待用户从推荐候选课题中拍板；选定后以 select (mode='autonomous') 锁定课题并自动推进全流程",
        )
        return base

    if phase == "paused":
        reason = (s["pause"] or {}).get("reason", "已暂停")
        open_q = unresolved(s) if s["selection"] else []
        used_q = [q for q in open_q if s["questions"][q].get("round")]
        if is_auto and used_q:
            base.update(
                stage="auto_resolve_doubt",
                autonomous_continue=True,
                reason=f"全自动模式：存在已用轮次的未决查新疑点 {used_q}，先由独立查新子代理补证 resolve 再 resume；若确实覆盖则 withdraw 或 reselect",
                tasks=[
                    {
                        "role": "novelty",
                        "target": s["selection"]["topic"],
                        "pack_cmd": pack_cmd("novelty", target=s["selection"]["topic"]),
                        "next_event": "resolve -> resume",
                    }
                ],
            )
            return base
        base.update(
            stage="paused",
            human_input_required=True,
            reason=f"项目已暂停：{reason}",
        )
        return base

    if phase == "research":
        if s["active"]:
            r = s["active"]
            rid = r["id"]
            steps = r["steps"]
            missing_drafts = [rt for rt in r["routes"] if f"{rt}.draft" not in steps]
            if missing_drafts:
                tasks = [
                    {
                        "role": "researcher",
                        "round": rid,
                        "route": rt,
                        "claim": r["routes"][rt],
                        "pack_cmd": pack_cmd("researcher", round_id=rid, route=rt),
                        "next_event": f"step {rt}.draft",
                    }
                    for rt in missing_drafts
                ]
                base.update(
                    stage="round_draft",
                    autonomous_continue=True,
                    parallelizable=len(tasks) > 1,
                    reason=f"轮次 {rid} 并行探索待提交草稿路线：{', '.join(missing_drafts)}",
                    tasks=tasks,
                )
                return base

            verify_tasks = []
            for rt in candidate_routes(r):
                if f"{rt}.proof" not in steps:
                    verify_tasks.append(
                        {
                            "role": "proof",
                            "round": rid,
                            "route": rt,
                            "claim": r["routes"][rt],
                            "pack_cmd": pack_cmd("proof", round_id=rid, route=rt),
                            "next_event": f"step {rt}.proof",
                        }
                    )
                if f"{rt}.adversary" not in steps:
                    verify_tasks.append(
                        {
                            "role": "adversary",
                            "round": rid,
                            "route": rt,
                            "claim": r["routes"][rt],
                            "pack_cmd": pack_cmd("adversary", round_id=rid, route=rt),
                            "next_event": f"step {rt}.adversary",
                        }
                    )
            if verify_tasks:
                base.update(
                    stage="round_verify",
                    autonomous_continue=True,
                    parallelizable=len(verify_tasks) > 1,
                    reason=f"轮次 {rid} 并行执行独立单稿重建验证与反例审查",
                    tasks=verify_tasks,
                )
                return base

            if "cross" in expected_steps(r) and "cross" not in steps:
                base.update(
                    stage="round_cross",
                    autonomous_continue=True,
                    parallelizable=False,
                    reason=f"轮次 {rid} 单稿与反例检查完成，委派独立横向复核者审查共同盲点",
                    tasks=[
                        {
                            "role": "cross",
                            "round": rid,
                            "pack_cmd": pack_cmd("cross", round_id=rid),
                            "next_event": "step cross",
                        }
                    ],
                )
                return base

            # All expected steps are complete -> ledger salvage + novelty check on passing routes + advisor + close
            passing = [
                rt
                for rt in candidate_routes(r)
                if steps.get(f"{rt}.proof", {}).get("pass") is True
                and steps.get(f"{rt}.adversary", {}).get("pass") is True
                and cross_passed(steps, rt)
            ]
            settle_tasks = [
                {
                    "role": "ledger",
                    "round": rid,
                    "pack_cmd": pack_cmd("ledger", round_id=rid),
                    "next_event": "register L / D + subgoal",
                }
            ]
            for rt in passing:
                settle_tasks.append(
                    {
                        "role": "novelty",
                        "round": rid,
                        "route": rt,
                        "claim": r["routes"][rt],
                        "pack_cmd": pack_cmd("novelty", round_id=rid, route=rt),
                        "next_event": f"close -> register {r['routes'][rt]}",
                    }
                )
            # The ledger always salvages intermediate results. Escalate process
            # diagnosis when technical review found trouble or the project is stuck.
            if len(passing) != len(r["routes"]) or unresolved(s) or s["stalled"]:
                settle_tasks.append(
                    {
                        "role": "advisor",
                        "pack_cmd": pack_cmd("advisor"),
                        "next_event": "close (含 failure_modes / prover_directives / verifier_directives)",
                    }
                )
            base.update(
                stage="round_settle",
                autonomous_continue=True,
                parallelizable=len(settle_tasks) > 1,
                reason=f"轮次 {rid} 全部验证步骤已完成，按任务表完成引理抢救、查新与必要诊断，汇齐后一次结算 close",
                tasks=settle_tasks,
            )
            return base

        # Research phase, between rounds.
        topic_id = s["selection"]["topic"]
        verified_claims = [k for k, _ in _active_nodes(s, "C", topic=topic_id)]
        open_subgoals = [g["id"] for g in s["subgoals"].values() if g["status"] == "open"]
        base["research_gate"] = research_gate(s, s.get("venue", {}).get("claims", verified_claims))
        pending = [
            k
            for k in _closure_deps(s, s.get("venue", {}).get("claims", verified_claims))
            if k.startswith("X")
            and s["nodes"][k].get("experiment")
            and not s.get("reruns", {}).get(k, {}).get("ok")
        ]
        if pending and not s.get("venue"):
            usable = [k for k in verified_claims if not set(_closure_deps(s, [k])).intersection(pending)]
            if research_gate(s, usable)["allowed"]:
                verified_claims = usable
                base["research_gate"] = research_gate(s, usable)
                pending = []
        if pending:
            base.update(
                stage="rerun",
                reason="缺少授权复跑",
                human_input_required=True,
                tasks=[dict(role="coordinator", target=k, next_event="rerun") for k in pending],
            )
            return base
        if verified_claims and base["research_gate"]["blockers"] == [MISSING_COMMITMENT]:
            base.update(
                stage="significance",
                autonomous_continue=True,
                reason=base["research_gate"]["blockers"][0],
                tasks=[
                    dict(
                        role="significance",
                        target=k,
                        pack_cmd=pack_cmd("significance", target=k),
                        next_event="significance",
                    )
                    for k in verified_claims
                ],
            )
            return base
        if base["research_gate"]["allowed"]:
            tasks = []
            missing = [k for k in verified_claims if k not in s.get("significance", {})]
            if missing and not s.get("venue"):
                base.update(
                    stage="significance",
                    autonomous_continue=True,
                    reason="独立评估主张价值",
                    tasks=[
                        dict(
                            role="significance",
                            target=k,
                            pack_cmd=pack_cmd("significance", target=k),
                            next_event="significance",
                        )
                        for k in missing
                    ],
                )
                return base
            if len(verified_claims) > 1:
                tasks.append(
                    {
                        "role": "advisor",
                        "pack_cmd": pack_cmd("advisor"),
                        "next_event": "比较多个已验证主张（假设/紧致度/参数成本）并选出最强组合",
                    }
                )
            tasks.append(
                {
                    "role": "venue",
                    "pack_cmd": pack_cmd("venue"),
                    "next_event": "venue_lock",
                }
            )
            base.update(
                stage="venue_selection",
                autonomous_continue=True,
                reason=f"已获得通过独立验证与查新的主张 {verified_claims} 且无未完成子目标，可定位正式投稿目标并进入自动写作",
                tasks=tasks,
            )
            if s.get("venue"):
                role = (
                    "coordinator"
                    if s.get("approval")
                    else "outline_review"
                    if s.get("outline")
                    else "outline"
                )
                task = dict(role=role, next_event="write" if role == "coordinator" else role)
                if role != "coordinator":
                    task["pack_cmd"] = pack_cmd(role)
                base.update(
                    stage="ready_to_write" if role == "coordinator" else role,
                    reason=task["next_event"],
                    tasks=[task],
                )
            return base

        if remaining == 0:
            base.update(
                stage="budget_exhausted",
                autonomous_continue=False,
                human_input_required=True,
                reason=(
                    f"已用完本批 {cfg['max_rounds']} 轮安全上限（当前已验证主张 {verified_claims}），"
                    "请向用户汇报账本成果、失败模式与死胡同；如需继续可由用户授权 new-batch 或 reselect"
                ),
            )
            return base

        tasks = []
        # Advice only. The coordinator still chooses distinct routes before begin.
        width = min(cfg["max_routes"], 1 + int(len(open_subgoals) > 1) + s["stalled"])
        base["suggested_routes"] = list(ROUTE_POOL[:width])
        if s["stalled"] >= 2:
            tasks.append(
                {
                    "role": "advisor",
                    "pack_cmd": pack_cmd("advisor"),
                    "next_event": "提供 diagnosis 与可区分检验 test（连续无进展 >= 2 轮必填），否则评估是否终止或 reselect",
                }
            )
        # With no history to distil, a single researcher already receives the
        # topic, goal, sources and constraints in its own isolated packet.
        cold_start = (
            width == 1
            and not s["total"]
            and not unresolved(s)
            and not _active_nodes(s, "LXCD")
            and not any(s["directives"].values())
            and not any(g["status"] != "open" for g in s["subgoals"].values())
        )
        if cold_start:
            tasks.append(
                {
                    "role": "coordinator",
                    "next_event": "无历史且仅 A 时直接 begin；若扩为多路则先逐路独立生成简报",
                }
            )
        else:
            tasks.append(
                {
                    "role": "summarizer",
                    "route": "A",
                    "pack_cmd": pack_cmd("summarizer", route="A"),
                    "next_event": "为每条计划路线独立生成简报后调用 begin（含 briefs）",
                }
            )
        base.update(
            stage="plan_next_round",
            autonomous_continue=True,
            reason=f"剩余轮次额度 {remaining}/{cfg['max_rounds']}（最多 {cfg['max_routes']} 路线并行），先去重并检查参数，再按任务表准备 begin",
            tasks=tasks,
        )
        return base

    if phase in ("writing", "review") and not s.get("venue"):
        base.update(
            stage="legacy", reason="旧稿请 reopen 并补录目标与大纲", tasks=[], autonomous_continue=False
        )
        return base

    if phase == "writing":
        if s.get("preflight"):
            base.update(
                stage="freeze",
                reason="冻结预检稿",
                autonomous_continue=True,
                tasks=[dict(role="coordinator", next_event="manuscript")],
            )
            return base
        base.update(
            stage="write_manuscript",
            autonomous_continue=True,
            reason="委派论文作者按正式目标模板撰写英文 LaTeX、建立主张映射并本地编译 PDF，完成后提交 preflight",
            tasks=[
                {
                    "role": "writer",
                    "pack_cmd": pack_cmd("writer"),
                    "next_event": "preflight",
                }
            ],
        )
        return base

    if phase == "review":
        mid = s["manuscript"]
        node = s["nodes"][mid]
        reviews = node.get("reviews", {})
        missing_roles = [rrole for rrole in REFEREES if rrole not in reviews]
        if missing_roles:
            tasks = [
                {
                    "role": "referee",
                    "referee_role": rrole,
                    "target": mid,
                    "pack_cmd": pack_cmd("referee", target=mid, referee_role=rrole),
                    "next_event": f"review {mid} {rrole}",
                }
                for rrole in missing_roles
            ]
            base.update(
                stage="blind_review",
                autonomous_continue=True,
                parallelizable=len(tasks) > 1,
                reason=f"稿件 {mid} 并行委派独立盲审角色：{', '.join(missing_roles)}",
                tasks=tasks,
            )
            return base

        uncleared = [rrole for rrole, rev in reviews.items() if not rev["cleared"]]
        if not uncleared:
            base.update(
                stage="final_audit",
                autonomous_continue=True,
                reason=f"稿件 {mid} 四方盲审均已关闭重大问题，先运行 audit-manuscript 静态扫描再由独立成稿审计员出具终审报告后 finish",
                tasks=[
                    {
                        "role": "static_audit",
                        "cmd": f"python3 -B tools/harness.py audit-manuscript {name} --id {mid}",
                        "next_event": "确认静态扫描通过",
                    },
                    {
                        "role": "auditor",
                        "target": mid,
                        "pack_cmd": pack_cmd("auditor", target=mid),
                        "next_event": f"finish {mid}",
                    },
                ],
            )
            return base

        can_revise = s["revisions"] < cfg["max_revisions"]
        technical = bool({"correctness", "novelty"}.intersection(uncleared))
        base.update(
            stage="triage_review",
            autonomous_continue=is_auto
            and (can_revise or "correctness" in uncleared or "novelty" in uncleared),
            human_input_required=not (
                is_auto and (can_revise or "correctness" in uncleared or "novelty" in uncleared)
            ),
            reason=(
                f"稿件 {mid} 存在未关闭审稿意见（{', '.join(uncleared)}）："
                "技术/正确性/查新缺口请 reopen 回研究（失效节点先 withdraw）；"
                + (
                    f"纯表述/排版问题请 revise 回写作（已用 {s['revisions']}/{cfg['max_revisions']} 次）"
                    if can_revise
                    else f"纯文字修订额度已用尽（{s['revisions']}/{cfg['max_revisions']}），请评估 reopen 或暂停复盘"
                )
            ),
            tasks=[
                {
                    "role": "coordinator",
                    "next_event": "reopen" if technical else ("revise" if can_revise else "pause"),
                }
            ],
        )
        return base

    if phase == "ready" and "packages" not in (s.get("final") or {}):
        base.update(
            stage="legacy_ready",
            human_input_required=True,
            reason="历史稿仅保留原审稿状态，重写请 reopen，不能按新版直接归档",
        )
        return base
    if phase == "ready":
        base.update(
            stage="ready_for_human",
            autonomous_continue=False,
            human_input_required=True,
            reason="全自动研究、写作、四方审稿与最终审计均已通过，请向用户交付匿名投稿包、内部作者包与中文研究总结（系统不自动外发投稿）",
        )
        return base

    base.update(
        stage="ended", autonomous_continue=False, human_input_required=False, reason="项目已终止"
    )
    return base


def repair_scope(state, seeds):
    """Forward closure only. A withdrawn premise never invalidates its siblings."""
    require(all(k in state["nodes"] for k in seeds), "未知证据")
    nodes = affected(state["nodes"], seeds)
    dirty = set(nodes)
    while True:
        more = {
            key
            for key, g in state["subgoals"].items()
            if g.get("evidence") in dirty or dirty.intersection(goal_inputs(g))
        }
        if more <= dirty:
            break
        dirty.update(more)
    return dict(
        affected=sorted(nodes),
        goals=sorted(dirty - nodes),
        claims=sorted(k for k in nodes if k.startswith("C")),
        manuscripts=sorted(k for k in nodes if k.startswith("M")),
        retained=sorted(
            k for k, n in state["nodes"].items() if k not in nodes and not n.get("withdrawn")
        ),
    )
