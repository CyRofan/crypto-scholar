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
        route
        for route in r["routes"]
        if (steps.get(f"{route}.draft") or {}).get("status") != "dead_end"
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
        require(
            key in s["nodes"] and not s["nodes"][key].get("withdrawn"), f"依赖无效或未登记 {key}"
        )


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
        "S": ("location", ""),
        "L": ("author verification", "from_round from_route"),
        "X": ("author reproduction raw", ""),
        "C": ("round route novelty performance", ""),
        "D": ("category summary reopen_if", "round route modes author verification"),
    }
    req_extra, opt_extra = extras[kind]
    fields(a, "op id deps file " + req_extra, opt_extra)
    deps = strings(a["deps"], "deps")
    valid(s, deps, "SLXCD")
    seal(a["file"])
    if kind == "S":
        string(a["location"], "location")
    elif kind in ("L", "X"):
        role = "verification" if kind == "L" else "reproduction"
        report = a[role]
        reviewed(report, seal)
        distinct([report], [string(a["author"], "author")])
        require(report["file"] != a["file"], "复核报告不能是原稿")
        if kind == "L":
            if "from_round" in a:
                src_round = s["rounds"].get(string(a["from_round"], "from_round"))
                require(src_round, "来源轮次不存在或尚未结算")
                if "from_route" in a:
                    require(string(a["from_route"], "from_route") in src_round["routes"], "来源路线不匹配")
            else:
                require("from_route" not in a, "指定 from_route 须同时提供 from_round")
        if kind == "X":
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
            ref_round = (
                s["active"]
                if s["active"] and s["active"]["id"] == rid
                else s["rounds"].get(rid)
            )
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
            r
            and not r["aborted"]
            and r["topic"] == s["selection"]["topic"]
            and route in r["routes"],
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
                audit["file"] != a["file"]
                and all(audit["file"] != v["file"] for v in steps.values()),
                "查新报告不能复用草稿或轮次步骤文件",
            )
        valid(s, audit["sources"], "S")
        seal(audit["file"])
        require(type(a["performance"]) is bool, "performance 须为布尔值")
        require(
            not a["performance"] or any(k.startswith("X") for k in deps), "性能主张缺少已复现的实验"
        )
        deps = deps + audit["sources"]
        declared = steps[route + ".draft"].get("deps", [])
        require(set(declared) <= set(deps), "主张缺少草稿声明的依赖，请核查版本或重审")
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
            require(
                a["status"] in ("candidate", "dead_end"), "draft status 限 candidate 或 dead_end"
            )
    elif label == "cross":
        fields(a, "op step file context independent", "pass verdicts")
        require(("pass" in a) != ("verdicts" in a), "cross 须提供 pass 或 verdicts 之一")
    else:
        fields(a, "op step file context independent pass")
    context = string(a["context"], "context")
    seal(a["file"])
    require(all(a["file"] != v["file"] for v in steps.values()), "步骤文件不可复用")
    require(
        not any(
            a["file"] == v["file"] for old in s["rounds"].values() for v in old["steps"].values()
        ),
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
        (s["writing"] and invalid.intersection(s["writing"]["claims"]))
        or s["manuscript"] in invalid
    ):
        s.update(phase="research", writing=None, manuscript=None, final=None, pause=None)


def apply(s, a, seal, *, replay=False):
    """Apply one event to a private state. Persist only after all checks pass."""
    require(isinstance(a, dict), "需要事件对象")
    op = string(a.get("op"), "op")
    phase = s["phase"]
    require(phase != "ended" or op == "withdraw", "项目已终止")

    def check(required="", optional="", phases=None):
        fields(a, "op " + required, optional)
        if phases:
            require(phase in phases.split(), f"{PHASE[phase]} 阶段不能执行 {op}")

    if op == "scope":
        check("domain user", "focus profiles constraints checklists references", "discover choose")
        payload = {k: v for k, v in a.items() if k != "op"}
        s["scope"] = scope_spec(payload)
        valid(s, s["scope"].get("references", []), "S")
        s["topics"] = []
        s["phase"] = "discover"
    elif op == "offer":
        check("topics", phases="discover choose")
        topics = rank(a["topics"], for_offer=not replay)
        for t in topics:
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
        s["topics"] = topics
        s["phase"] = "choose" if any(not t["excluded"] for t in topics) else "discover"
    elif op == "select":
        check(
            "topic user commitment target",
            "question mode max_rounds max_routes max_revisions",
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
        mode = a.get("mode", "supervised")
        require(mode in AUTONOMY_MODES, f"无效运行模式 {mode}，可选 {list(AUTONOMY_MODES)}")
        cfg = default_config(mode)
        if "max_rounds" in a:
            mr = a["max_rounds"]
            require(type(mr) is int and 1 <= mr <= 50, "max_rounds 须为 1–50 的整数")
            cfg["max_rounds"] = mr
        if "max_routes" in a:
            mrt = a["max_routes"]
            require(type(mrt) is int and 1 <= mrt <= len(ROUTE_POOL), f"max_routes 须为 1–{len(ROUTE_POOL)} 的整数")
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
                    v["context"]
                    for r in rounds
                    for k, v in r["steps"].items()
                    if k.endswith(".draft")
                }
                draft_files = {
                    v["file"]
                    for r in rounds
                    for k, v in r["steps"].items()
                    if k.endswith(".draft")
                }
                require(ctx not in draft_contexts, "解除疑点须由独立于草稿作者的上下文完成")
                require(a["file"] not in draft_files, "解除疑点报告不能复用草稿文件")
        if "sources" in a:
            valid(s, strings(a["sources"], "sources", 1), "S")
        if "paths" in a or "scope" in a:
            require("paths" in a and "scope" in a, "结构化解除记录须同时提供 paths 和 scope")
            check_search(a, "clear", a.get("sources"))
        s["questions"][key]["resolution"] = a["file"]
    elif op == "begin":
        check("routes", "diagnosis test briefs", "research")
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
        check("id title status", "parent depends_on evidence note", "research paused")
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
            valid(s, [ev], "LCX")
            goal["evidence"] = ev
        elif "evidence" in a:
            ev = string(a["evidence"], "evidence")
            valid(s, [ev], "SLXCD")
            goal["evidence"] = ev
        if "note" in a:
            goal["note"] = string(a["note"], "note")
        s["subgoals"][gid] = goal
    elif op == "new-batch":
        check("user", phases="research")
        string(a["user"], "user")
        require(s["used"] >= s["config"]["max_rounds"] and not s["active"], "原批次尚未完成")
        s.update(used=0, batch=s["batch"] + 1)
    elif op == "register":
        kind = identifier(a.get("id"), "SLXCD")[0]
        if kind in ("S", "D"):
            require(
                phase in ("discover", "choose", "research", "paused"),
                f"当前阶段不能登记 {kind}",
            )
        else:
            require(phase in ("research", "paused"), "须处于研究或补证阶段")
        register(s, a, seal, replay=replay)
    elif op == "withdraw":
        check("id reason")
        withdraw(s, a["id"], string(a["reason"], "reason"))
    elif op == "write":
        check("claims target file", phases="research")
        require(not s["active"] and not unresolved(s), "研究未结算或有未决疑点")
        claims = strings(a["claims"], "claims", 1)
        valid(s, claims, "C")
        if not replay:
            for claim in claims:
                require(
                    novelty(s["nodes"][claim]["novelty"])["eligible"],
                    f"{claim} 缺少可复核的查新路径，请先补查并升版",
                )
        require(
            all(s["nodes"][k]["topic"] == s["selection"]["topic"] for k in claims),
            "主张不属于当前选题",
        )
        string(a["target"], "target")
        seal(a["file"])
        s.update(phase="writing", writing=a)
    elif op == "manuscript":
        check("id author pdf source", phases="writing")
        key = identifier(a["id"], "M")
        string(a["author"], "author")
        for f, suffix in (("pdf", ".pdf"), ("source", ".tex")):
            require(string(a[f], f).lower().endswith(suffix), f"缺少 {suffix}")
            require(not any(n.get(f) == a[f] for n in s["nodes"].values()), "稿件文件请按版本保存")
            seal(a[f])
        publish_node(s, key, s["writing"]["claims"], dict(a, reviews={}))
        s.update(phase="review", manuscript=key)
    elif op == "review":
        check("id role report cleared", phases="review")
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
        distinct([v["report"] for v in reviews.values()] + [a["report"]], excluded)
        reviews[role] = a
    elif op == "finish":
        check("id checks report", phases="review")
        require(a["id"] == s["manuscript"], "审计版本不符")
        node = s["nodes"][a["id"]]
        reviews = node["reviews"]
        require(
            set(reviews) == set(REFEREES) and all(v["cleared"] for v in reviews.values()),
            "尚缺三份已关闭重大问题的独立审稿报告",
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
        distinct([v["report"] for v in reviews.values()] + [a["report"]], excluded)
        node["audit"] = a
        s.update(phase="ready", final=a)
    elif op == "revise":
        check("reason", phases="review")
        string(a["reason"], "reason")
        max_revisions = s["config"]["max_revisions"]
        require(s["revisions"] < max_revisions, f"{max_revisions} 次文字修订已用完，先暂停复盘或返回研究")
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
            require(
                not any(s["questions"][q]["round"] for q in unresolved(s)), "先解除已用额度的疑点"
            )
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
    item = s["catalog"].get(topic_id)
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
        k: scope[k]
        for k in ("domain", "focus", "profiles", "constraints", "checklists")
        if k in scope
    }


def _domain_guides(scope, role):
    profiles = (scope or {}).get("profiles") or []
    if role == "scout":
        guides = ["docs/topic-selection.md", "docs/novelty-review.md", "docs/domain-profiles.md"]
    elif role == "novelty":
        guides = ["docs/novelty-review.md", "docs/domain-profiles.md"]
    elif role in ("summarizer", "researcher", "experimenter", "proof", "adversary", "cross", "lemma"):
        guides = ["docs/cryptography-verification.md", "docs/domain-profiles.md"]
    elif role in ("venue", "writer", "referee", "auditor"):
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
        tools.append("audit-manuscript")
    if role in ("researcher", "experimenter", "proof", "adversary", "cross", "lemma", "referee"):
        if "lattice" in profiles:
            tools.append("lattice")
        if not profiles or any(p != "lattice" for p in profiles):
            tools.append("crypto")
    if role in ("experimenter", "proof", "cross", "lemma") and (
        not profiles or any(p in ("foundations", "implementation", "zk", "mpc-protocols") for p in profiles)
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

    if role == "scout":
        sources = []
        for key, node in _active_nodes(s, "S"):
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
            "previous_topics": [t["id"] for t in s["topics"]],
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
        past = [
            old for _, old in sorted(s["rounds"].items()) if old["topic"] == topic_id
        ][-3:]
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
            ["sibling_route_current_round", "other_routes_unverified_drafts", "sibling_summarizer_briefs"]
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
            ["sibling_route_current_round", "other_routes_unverified_drafts", "sibling_summarizer_briefs"]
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
                target_info = {"round": r["id"], "route": route, "claim": r["routes"][route], "file": draft["file"]}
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
        # A reading order, never an access restriction or an assertion of completeness.
        if not all(d.get("deps") for d in drafts):
            return
        seeds = {k for d in drafts for k in d["deps"]}
        missing = sorted(k for k in seeds if s["nodes"][k].get("withdrawn"))
        packet["context"]["dependency_files"] = {
            k: s["nodes"][k]["file"] for k in _closure_deps(s, seeds)
            if k[0] in "SLX" and s["nodes"][k]["file"] in packet["allowed_files"]
        }
        if missing:
            packet["context"]["withdrawn_deps"] = missing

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
                tfile = _topic_file(s, target)
                require(tfile, f"未找到课题 {target}")
                add_file(tfile)
                target_info = {"kind": "topic", "id": target, "file": tfile}
            else:
                node = s["nodes"].get(target)
                if node and not node.get("withdrawn"):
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
        past = [
            old
            for _, old in sorted(s["rounds"].items())
            if old["topic"] == topic_id
        ][-3:]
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

    if role == "writer":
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
                    if (not node.get("withdrawn") and node.get("reviews")
                            and set(node["deps"]) == set(claims)):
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
            add_file(s["nodes"][dep].get("file"))
        excluded = (
            {node["author"]}
            | claim_authors(s, node["deps"])
            | {v["report"]["context"] for v in node.get("reviews", {}).values()}
        )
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
            target_info = {"id": target, "file": lnode["file"], "deps": lnode["deps"]}
        else:
            add_file(string(target, "target"))
            target_info = {"file": target}
    for _, node in _active_nodes(s, "SL"):
        add_file(node["file"])
    packet["forbidden"].extend(["parent_draft_conclusion", "author_confidence", "other_step_reviews"])
    packet["excluded_contexts"] = sorted(excluded)
    packet["context"] = {
        "target": target_info,
        "allowed_deps": [k for k, _ in _active_nodes(s, "SL")],
        "verifier_directives": list(s["directives"]["verifier"]),
    }
    return packet


def build_plan(s):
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
                {"role": "scout", "pack_cmd": pack_cmd("scout"), "next_event": "register S / offer"},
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
        if verified_claims and not unresolved(s) and not open_subgoals:
            tasks = []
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
                    "next_event": "write",
                }
            )
            base.update(
                stage="ready_to_write",
                autonomous_continue=True,
                reason=f"已获得通过独立验证与查新的主张 {verified_claims} 且无未完成子目标，可定位正式投稿目标并进入自动写作",
                tasks=tasks,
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
            width == 1 and not s["total"] and not unresolved(s)
            and not _active_nodes(s, "LXCD") and not any(s["directives"].values())
            and not any(g["status"] != "open" for g in s["subgoals"].values())
        )
        if cold_start:
            tasks.append({
                "role": "coordinator",
                "next_event": "无历史且仅 A 时直接 begin；若扩为多路则先逐路独立生成简报",
            })
        else:
            tasks.append({
                "role": "summarizer",
                "route": "A",
                "pack_cmd": pack_cmd("summarizer", route="A"),
                "next_event": "为每条计划路线独立生成简报后调用 begin（含 briefs）",
            })
        base.update(
            stage="plan_next_round",
            autonomous_continue=True,
            reason=f"剩余轮次额度 {remaining}/{cfg['max_rounds']}（最多 {cfg['max_routes']} 路线并行），先去重并检查参数，再按任务表准备 begin",
            tasks=tasks,
        )
        return base

    if phase == "writing":
        base.update(
            stage="write_manuscript",
            autonomous_continue=True,
            reason="委派论文作者按正式目标模板撰写英文 LaTeX、建立主张映射并本地编译 PDF，完成后提交 manuscript",
            tasks=[
                {
                    "role": "writer",
                    "pack_cmd": pack_cmd("writer"),
                    "next_event": "manuscript",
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
                reason=f"稿件 {mid} 三方盲审均已关闭重大问题，先运行 audit-manuscript 静态扫描再由独立成稿审计员出具终审报告后 finish",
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
        base.update(
            stage="triage_review",
            autonomous_continue=is_auto and (can_revise or "correctness" in uncleared or "novelty" in uncleared),
            human_input_required=not (is_auto and (can_revise or "correctness" in uncleared or "novelty" in uncleared)),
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
                    "next_event": "reopen（技术缺口）或 revise（纯表述返修）",
                }
            ],
        )
        return base

    if phase == "ready":
        base.update(
            stage="ready_for_human",
            autonomous_continue=False,
            human_input_required=True,
            reason="全自动研究、写作、三方审稿与最终审计均已通过，请向用户交付匿名投稿包、内部作者包与中文研究总结（系统不自动外发投稿）",
        )
        return base

    base.update(stage="ended", autonomous_continue=False, human_input_required=False, reason="项目已终止")
    return base
