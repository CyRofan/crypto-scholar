"""Replayable research protocol. Transitions cannot run tools or contact a model."""

import re

from checks import (
    FINAL,
    REFEREES,
    affected,
    distinct,
    fields,
    identifier,
    novelty,
    rank,
    require,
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


def initial(name):
    return {
        "project": name,
        "phase": "discover",
        "batch": 1,
        "used": 0,
        "total": 0,
        "stalled": 0,
        "topics": [],
        "catalog": {},
        "selection": None,
        "questions": {},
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


def expected_steps(r):
    return [
        f"{route}.{task}" for route in r["routes"] for task in ("draft", "proof", "adversary")
    ] + ["cross"]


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
    key = identifier(a.get("id"), "SLXC")
    kind = key[0]
    extras = {
        "S": "location",
        "L": "author verification",
        "X": "author reproduction raw",
        "C": "round route novelty performance",
    }
    fields(a, "op id deps file " + extras[kind])
    deps = strings(a["deps"], "deps")
    valid(s, deps, "SLXC")
    seal(a["file"])
    if kind == "S":
        string(a["location"], "location")
    elif kind in ("L", "X"):
        role = "verification" if kind == "L" else "reproduction"
        report = a[role]
        reviewed(report, seal)
        distinct([report], [string(a["author"], "author")])
        require(report["file"] != a["file"], "复核报告不能是原稿")
        if kind == "X":
            for path in strings(a["raw"], "raw", 1):
                require(path not in (a["file"], report["file"]), "原始数据不能是报告")
                seal(path)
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
        for label in (route + ".proof", route + ".adversary", "cross"):
            require(steps[label]["pass"] is True, f"复核未通过 {label}")
        require(
            a["file"] == steps[route + ".draft"]["file"] and key == r["routes"][route],
            "主张或文件与所审版本不符",
        )
        audit = a["novelty"]
        require(
            novelty(audit, replay=replay)["eligible"] and audit["claim"] == key,
            "查新未放行或版本不符",
        )
        valid(s, audit["sources"], "S")
        seal(audit["file"])
        require(type(a["performance"]) is bool, "performance 须为布尔值")
        require(
            not a["performance"] or any(k.startswith("X") for k in deps), "性能主张缺少已复现的实验"
        )
        deps = deps + audit["sources"]
        a = dict(a, topic=r["topic"])
    publish_node(s, key, deps, a)


def step(s, a, seal):
    r = s["active"]
    require(r, "尚未签发轮次")
    label = string(a.get("step"), "step")
    steps = r["steps"]
    require(label in expected_steps(r) and label not in steps, "不属于本轮或已完成")
    draft = label.endswith(".draft")
    fields(a, "op step file context" + ("" if draft else " independent pass"))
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
        else:
            require(label[0] + ".draft" in steps, "先提交对应草稿")
        require(type(a["pass"]) is bool and a["independent"] is True, "需要独立结论")
        require(context not in [v["context"] for v in steps.values()], "需另一个独立上下文")
    steps[label] = a


def withdraw(s, key, reason):
    valid(s, [key], "SLXCM")
    invalid = affected(s["nodes"], [key])
    for k in invalid:
        s["nodes"][k].setdefault("withdrawn", {"source": key, "reason": reason})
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

    if op == "offer":
        check("topics", phases="discover choose")
        topics = rank(a["topics"], for_offer=not replay)
        for t in topics:
            seal(t["file"])
            # Rank and inclusion are derived from the current pool, not identity.
            snapshot = {k: v for k, v in t.items() if k not in ("score", "excluded")}
            require(
                s["catalog"].setdefault(t["id"], snapshot) == snapshot,
                f"课题 {t['id']} 内容已冻结，修改请升版",
            )
        s["topics"] = topics
        s["phase"] = "choose" if any(not t["excluded"] for t in topics) else "discover"
    elif op == "select":
        check("topic user commitment target", "question", "choose")
        t = next((t for t in s["topics"] if t["id"] == a["topic"] and not t["excluded"]), None)
        require(t, "未推荐或已淘汰的课题")
        if not replay and t["novelty"] == "clear":
            require(t.get("paths") and t.get("scope"), "旧课题请补查后重新提交新版本")
        for f in ("user", "commitment", "target"):
            string(a[f], f)
        s.update(phase="research", selection=a, stalled=0)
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
        check("id file", phases="research paused")
        key = string(a["id"], "id")
        require(s["selection"] and key in unresolved(s), "疑点不存在或已解除")
        seal(a["file"])
        s["questions"][key]["resolution"] = a["file"]
    elif op == "begin":
        check("routes", "diagnosis test", "research")
        require(not s["active"] and s["used"] < 3, "本轮未结束或本批额度已满")
        routes = a["routes"]
        require(isinstance(routes, dict) and set(routes) in ({"A"}, {"A", "B"}), "路线限 A 或 A、B")
        for key in routes.values():
            identifier(key, "C")
            require(key not in s["nodes"], "主张版本已登记")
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
        s["active"] = {"id": rid, "topic": s["selection"]["topic"], "routes": routes, "steps": {}}
    elif op == "step":
        require(phase == "research", "当前不能推进")
        step(s, a, seal)
    elif op in ("close", "abort"):
        check("file progress" if op == "close" else "file reason", phases="research")
        r = s["active"]
        require(r, "没有待结算的轮次")
        if op == "close":
            require(set(r["steps"]) == set(expected_steps(r)), "本轮仍有未完成步骤")
            require(type(a["progress"]) is bool, "progress 须为布尔值")
        else:
            string(a["reason"], "reason")
        seal(a["file"])
        r.update(summary=a["file"], aborted=op == "abort")
        s["rounds"][r["id"]] = r
        s.update(active=None, stalled=0 if a.get("progress") else s["stalled"] + 1)
        if unresolved(s):
            suspend(s, "疑点已用完一轮，须补充材料后解除")
    elif op == "new-batch":
        check("user", phases="research")
        string(a["user"], "user")
        require(s["used"] == 3 and not s["active"], "原批次尚未完成")
        s.update(used=0, batch=s["batch"] + 1)
    elif op == "register":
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
            ),
            "不得沿用其他稿件的审稿报告",
        )
        distinct([v["report"] for v in reviews.values()] + [a["report"]], [node["author"]])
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
        distinct([v["report"] for v in reviews.values()] + [a["report"]], [node["author"]])
        s.update(phase="ready", final=a)
    elif op == "revise":
        check("reason", phases="review")
        string(a["reason"], "reason")
        require(s["revisions"] < 2, "两次文字修订已用完，先暂停复盘或返回研究")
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
