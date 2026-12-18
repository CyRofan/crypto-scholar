"""Table-driven replayable state transitions supporting contracts 1–12."""

import re
from datetime import datetime

from checks import (
    FINAL,
    REFEREES,
    check_contract_compatibility,
    check_search,
    distinct,
    fields,
    identifier,
    novelty,
    numeric,
    rank,
    rank_venues,
    require,
    scope_spec,
    string,
    strings,
    submission_profile,
    valid_tolerance,
    validate_crypto_contract,
    venue_policy,
)

from .failures import check_retry, close_failures, paused_routes, review_failure
from .leases import ACTIVE, CLOSED, DEFAULT_SECONDS, expired, renew, start_lease
from .state import (
    AUTONOMY_MODES,
    CURRENT_CONTRACT,
    DEAD_END_CATEGORIES,
    PERSPECTIVES,
    PHASE,
    ROLE_PROMPTS,
    ROUTE_POOL,
    SUBGOAL_STATUSES,
    _closure_deps,
    _merge_directives,
    candidate_routes,
    check_cycles,
    check_outline,
    claim_authors,
    cross_passed,
    default_config,
    discovery_coverage,
    effective_reviews,
    evidence_authors,
    expected_steps,
    goal_inputs,
    outline_sources,
    publish_node,
    question,
    research_gate,
    reviewed,
    surviving_routes,
    suspend,
    unresolved,
    valid,
    validate_rerun,
    withdraw,
)


def _check_op(s, a, required="", optional="", phases=None):
    fields(a, "op " + required, optional)
    if phases:
        phase = s["phase"]
        require(phase in phases.split(), f"{PHASE[phase]} 阶段不能执行 {a['op']}")


def register(s, a, seal, *, replay=False, contract=CURRENT_CONTRACT):
    key = identifier(a.get("id"), "SLXCD")
    kind = key[0]
    summary_opt = " summary" if contract >= 5 else ""
    contract_opt = " crypto_contract" if contract >= 5 else ""
    if contract >= 7:
        contract_opt += " applicability"
    extras = {
        "S": ("location", "kind access_level" + summary_opt + (" previous" if contract >= 6 else "")),
        "L": ("author verification", "from_round from_route component" + summary_opt + contract_opt),
        "X": ("author reproduction raw", "experiment" + summary_opt),
        "C": ("round route novelty performance", "numeric_assertions covers components" + summary_opt + contract_opt),
        "D": ("category summary reopen_if", "round route modes author verification"),
    }
    req_extra, opt_extra = extras[kind]
    fields(a, "op id deps file " + req_extra, opt_extra.strip())
    deps = strings(a["deps"], "deps")
    valid(s, deps, "SLXCD")
    seal(a["file"])

    if "summary" in a and kind != "D":
        string(a["summary"], "summary")

    validated_cc = None
    if "crypto_contract" in a:
        validated_cc = validate_crypto_contract(a["crypto_contract"])

    if kind == "S":
        require(a.get("access_level", "full_pdf") in ("full_pdf", "abstract_only"), "来源访问级别无效")
        if "previous" in a:
            prev = identifier(a["previous"], "S")
            valid(s, [prev], "S")
            stem, version = prev.split("@")
            old = s["nodes"][prev]
            require(key == f"{stem}@{int(version)+1}" and old.get("access_level") == "abstract_only"
                    and a.get("access_level") == "full_pdf" and a["file"].lower().endswith(".pdf")
                    and a["location"] == old["location"] and deps == old["deps"]
                    and a.get("kind", "public") == old.get("kind", "public"), "补读来源版本或元数据不符")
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
                    require(string(a["from_route"], "from_route") in src_round["routes"], "来源路线不匹配")
            else:
                require("from_route" not in a, "指定 from_route 须同时提供 from_round")
        if kind == "X":
            if "experiment" in a:
                exp = a["experiment"]
                if contract >= 7 and "measurement" in exp:
                    from crypto_checks.experiment_audit import validate_protocol
                    validate_protocol(exp)
                    seal(exp["baseline_config"])
                else:
                    fields(exp, "script input output seed environment tolerance", "mode")
                    string(exp["environment"], "environment")
                require("mode" not in exp or exp["mode"] == "kv_numeric", "实验比对模式无效")
                require(
                    exp["script"].endswith(".py") and valid_tolerance(exp["tolerance"]),
                    "仅支持 Python，容差须为非负十进制字符串或 0",
                )
                for field in ("script", "input", "output"):
                    seal(exp[field])
                string(exp["seed"], "seed")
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
    else:  # C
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
            require(steps.get(label, {}).get("pass") is True, f"复核未通过 {label}")
        require(cross_passed(steps, route), f"复核未通过 cross({route})")
        require(
            a["file"] == steps[route + ".draft"]["file"] and key == r["routes"][route],
            "主张或文件与所审版本不符",
        )
        audit = a["novelty"]
        require(novelty(audit, replay=replay)["eligible"] and audit["claim"] == key, "查新未放行或版本不符")
        if not replay:
            require(audit.get("independent") is True and "context" in audit, "主张查新须记录独立审查上下文")
            require(audit["context"] != steps[route + ".draft"]["context"], "查新审查者不能与草稿作者同一上下文")
            require(
                audit["file"] != a["file"] and all(audit["file"] != v["file"] for v in steps.values()),
                "查新报告不能复用草稿或轮次步骤文件",
            )
        valid(s, audit["sources"], "S")
        seal(audit["file"])
        if contract >= 7 and a.get("performance") is True:
            for key_x in (k for k in deps if k.startswith("X")):
                require(s["nodes"][key_x].get("experiment", {}).get("measurement"), f"{key_x} 缺实验比较协议")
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

    if validated_cc is not None:
        dep_contracts = [
            (dep_id, s["nodes"][dep_id].get("crypto_contract"))
            for dep_id in _closure_deps(s, deps)
            if dep_id in s["nodes"] and s["nodes"][dep_id].get("crypto_contract")
        ]
        compat_issues = check_contract_compatibility(validated_cc, dep_contracts)
        require(not compat_issues, "密码学契约冲突：" + "；".join(compat_issues))
        a = dict(a, crypto_contract=validated_cc)

    if contract >= 7 and kind in "LC":
        from crypto_checks.assumption_registry import audit_assumptions
        audit = audit_assumptions({**s["nodes"], key: dict(a, deps=deps)}, [key])
        require(audit["ok"], "、".join(audit["issues"]))
    publish_node(s, key, deps, a)


def step(s, a, seal, *, contract=CURRENT_CONTRACT):
    r = s["active"]
    require(r, "尚未签发轮次")
    label = string(a.get("step"), "step")
    steps = r["steps"]
    exp = expected_steps(r, contract=contract)
    require(label in exp and label not in steps, "不属于本轮或已完成")
    draft = label.endswith(".draft")
    if draft:
        opt = "status deps precheck" if contract >= 5 else "status deps"
        fields(a, "op step file context", opt)
        if "deps" in a:
            valid(s, strings(a["deps"], "deps", 1), "SLX")
        if "status" in a:
            require(a["status"] in ("candidate", "dead_end"), "draft status 限 candidate 或 dead_end")
        if "precheck" in a:
            pre = a["precheck"]
            fields(pre, "tool ok", "mode vacuous bottleneck_hop issues")
            string(pre["tool"], "precheck.tool")
            require(type(pre["ok"]) is bool, "precheck.ok 须为布尔值")
            if "vacuous" in pre:
                require(type(pre["vacuous"]) is bool, "precheck.vacuous 须为布尔值")
    elif label == "cross":
        fields(a, "op step file context independent", "pass verdicts")
        require(("pass" in a) != ("verdicts" in a), "cross 须提供 pass 或 verdicts 之一")
    elif label.endswith(".proof") and contract >= 5:
        fields(a, "op step file context independent pass", "fatal")
        if "fatal" in a:
            require(type(a["fatal"]) is bool, "fatal 须为布尔值")
            require(not a["fatal"] or a["pass"] is False, "仅当 pass=false 时才可标记 fatal=true")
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
            require(len(steps) == len(exp) - 1, "先完成各路线")
            require(a["independent"] is True, "需要独立结论")
            if "pass" in a:
                require(type(a["pass"]) is bool, "pass 须为布尔值")
            else:
                verdicts = a["verdicts"]
                candidates = set(candidate_routes(r))
                survivors = set(surviving_routes(r))
                allowed_keys = (survivors, candidates) if contract >= 5 else (candidates,)
                require(
                    isinstance(verdicts, dict)
                    and set(verdicts) in allowed_keys
                    and all(type(val) is bool for val in verdicts.values()),
                    "verdicts 须为全部候选路线给出布尔判定",
                )
        else:
            require(label[0] + ".draft" in steps, "先提交对应草稿")
            require(type(a["pass"]) is bool and a["independent"] is True, "需要独立结论")
        require(context not in [v["context"] for v in steps.values()], "需另一个独立上下文")
    steps[label] = a


# --- Individual op handlers ---

def _op_scope(s, a, seal, *, replay, now, contract, checking_archives):
    _check_op(s, a, "domain user", "focus profiles constraints checklists references", "discover choose")
    payload = {k: v for k, v in a.items() if k != "op"}
    s["scope"] = scope_spec(payload)
    s.pop("current_map", None)
    if contract >= 4:
        s["scope_epoch"] = s.get("scope_epoch", 0) + 1
    valid(s, s["scope"].get("references", []), "S")
    s["topics"] = []
    s["phase"] = "discover"


def _op_research_map(s, a, seal, *, replay, now, contract, checking_archives):
    _check_op(s, a, "version axes omitted file", "empty_reason", "discover choose")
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


def _op_topic_draft(s, a, seal, *, replay, now, contract, checking_archives):
    _check_op(s, a, "id title file author perspective", "distinction", "discover choose")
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


def _op_significance(s, a, seal, *, replay, now, contract, checking_archives):
    _check_op(s, a, "target report confidence", "covers", "discover choose research")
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


def _op_offer(s, a, seal, *, replay, now, contract, checking_archives):
    _check_op(s, a, "topics", phases="discover choose")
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
        snapshot = {k: v for k, v in t.items() if k not in ("score", "excluded")}
        require(
            s["catalog"].setdefault(t["id"], snapshot) == snapshot,
            f"课题 {t['id']} 内容已冻结，修改请升版",
        )
    if contract >= 4:
        selected = [t["id"] for t in topics if not t["excluded"]]
        scan = discovery_coverage(s)
        for key in selected:
            require(s["drafts"][key].get("scope_epoch", 0) == s.get("scope_epoch", 0), "选题范围已变")
            if s.get("current_map"):
                require(s["drafts"][key].get("map_version") == s["current_map"], "旧批次题面须重新登记")
            if scan["duplicates"].get(key):
                require(s["drafts"][key].get("distinction"), "同名候选须说明实质差异")
        s.setdefault("offers", []).append(dict(display=selected, coverage=scan))
    s["topics"] = topics
    s["phase"] = "choose" if any(not t["excluded"] for t in topics) else "discover"


def _op_select(s, a, seal, *, replay, now, contract, checking_archives):
    _check_op(
        s,
        a,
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


def _op_reselect(s, a, seal, *, replay, now, contract, checking_archives):
    _check_op(s, a, "reason", phases="research paused writing review ready")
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


def _op_issue(s, a, seal, *, replay, now, contract, checking_archives):
    _check_op(s, a, "id detail", phases="research")
    question(s, a["id"], a["detail"])


def _op_resolve(s, a, seal, *, replay, now, contract, checking_archives):
    _check_op(s, a, "id file", "context independent paths scope sources", "research paused")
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


def _op_task(s, a, seal, *, replay, now, contract, checking_archives):
    optional = "request context attempt receipt reason resources"
    if contract >= 10 and a.get("status") == "planned":
        optional += " deferred pack_bytes resource_hashes"
        if contract >= 11:
            optional += " lease_seconds"
    _check_op(s, a, "task_id status input_digest", optional)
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
                and (item["attempt"] >= a["attempt"] or item["status"] not in (CLOSED if contract >= 11 else ("failed", "invalid")))
                for item in tasks.values()
            ),
            "任务重复",
        )
        if contract >= 10:
            require(type(a.get("pack_bytes")) is int and a["pack_bytes"] > 0, "缺任务包计量")
            require(isinstance(a.get("resources"), dict) and isinstance(a.get("resource_hashes"), list)
                    and set(a["resource_hashes"]) == set(a["resources"])
                    and all(type(v) is int and v > 0 for v in a["resources"].values()), "任务输入计量无效")
            require(isinstance(a.get("deferred"), dict)
                    and all(re.fullmatch("[a-f0-9]{64}", sha) for sha in a["deferred"].values()), "补件摘要无效")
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
        if contract >= 11:
            start_lease(tasks[key], now, a.get("lease_seconds", DEFAULT_SECONDS))
        return

    require(current["input_digest"] == a["input_digest"], "任务输入已变化")
    stages = ["planned", "dispatched", "running", "returned", "validated", "committed"]
    require(current["status"] in stages[:-1], "任务已关闭")
    if contract >= 11:
        if status in ("cancelled", "superseded"):
            require(current["status"] in ACTIVE, "已有回执，须先核验，不能自动取消或替代")
        if status == "expired":
            require(expired(current, now), "租约尚未到期")
        elif status not in CLOSED:
            require(not expired(current, now), "任务租约已过期，先执行 recover", "E_STATE_LEASE_EXPIRED", field="task_id", received=key)
        if status in CLOSED:
            fields(a, "op task_id status input_digest reason")
        elif status == "returned":
            fields(a, "op task_id status input_digest receipt")
        else:
            fields(a, "op task_id status input_digest")
    if status in (CLOSED if contract >= 11 else ("failed", "invalid")):
        current["reason"] = string(a.get("reason"), "reason")
    else:
        require(status == stages[stages.index(current["status"]) + 1], "任务阶段错误")
    if status == "returned":
        receipt = a["receipt"]
        fields(
            receipt,
            "context verdict evidence_files limitations proposed_events",
            "seconds tokens task_id target input_digest cached_tokens reasoning_tokens"
            + (" input_tokens output_tokens" if contract >= 10 else ""),
        )
        require(receipt["context"] == current["context"], "上下文冲突")
        string(receipt["verdict"], "verdict")
        require(isinstance(receipt["proposed_events"], list), "提议必须是事件列表")
        if contract >= 3:
            require(
                all(
                    isinstance(e, dict) and e.get("op") not in (("task", "rerun", "pack_expand", "task_renew") if contract >= 11 else
                                       ("task", "rerun", "pack_expand") if contract >= 10 else ("task", "rerun"))
                    for e in receipt["proposed_events"]
                ),
                "回执不能嵌套调度或脚本",
            )
            require(isinstance(receipt["limitations"], list), "限制须为列表")
            for field in ("seconds", "tokens", "cached_tokens", "reasoning_tokens", "input_tokens", "output_tokens"):
                if field in receipt:
                    require(type(receipt[field]) is int and receipt[field] >= 0, "用量须为非负整数")
        for path in strings(receipt["evidence_files"], "evidence_files", 1):
            seal(path)
        current["receipt"] = receipt
    if contract >= 4 and status == "dispatched":
        current["dispatched"] = True
    if contract >= 11:
        if status in ACTIVE:
            start_lease(current, now, current.get("lease_seconds", DEFAULT_SECONDS))
        else:
            current.pop("lease_until", None)
    current["status"] = status


def _op_pack_expand(s, a, seal, *, contract, **kwargs):
    require(contract >= 10, "补件事件需要 contract 10")
    fields(a, "op task_id input_digest path reason sha256 size")
    task = s.get("tasks", {}).get(a["task_id"])
    require(task and task["status"] in ("dispatched", "running"), "仅已派发或运行中的任务可补件")
    require(not expired(task, kwargs.get("now")), "任务租约已过期")
    require(task["input_digest"] == a["input_digest"], "补件任务摘要不符")
    path = string(a["path"], "path")
    require(task.get("deferred", {}).get(path) == a["sha256"], "不在原始补件白名单")
    require(type(a["size"]) is int and a["size"] > 0, "补件大小无效")
    string(a["reason"], "reason")
    rows = task.setdefault("expansions", [])
    require(not any(row["path"] == path for row in rows), "该任务已取得此补件")
    seal(path)
    rows.append(a)


def _op_begin(s, a, seal, *, replay, now, contract, checking_archives):
    _check_op(s, a, "routes", "diagnosis test briefs activity" + (" differences" if contract >= 7 else ""), "research")
    max_rounds = s["config"]["max_rounds"]
    max_routes = s["config"]["max_routes"]
    require(not s["active"] and s["used"] < max_rounds, "本轮未结束或本批额度已满")
    routes = a["routes"]
    if contract >= 7:
        check_retry(s, a)
    blocked = paused_routes(s) if contract >= 7 else set()
    available = [r for r in ROUTE_POOL[:max_routes] if r not in blocked]
    allowed_sets = {frozenset(available[:k]) for k in range(1, len(available) + 1)}
    require(
        isinstance(routes, dict) and frozenset(routes) in allowed_sets,
        f"路线须为可用路线 {available} 的非空前缀",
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
    if a.get("differences"):
        active["differences"] = a["differences"]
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


def _op_step(s, a, seal, *, replay, now, contract, checking_archives):
    require(s["phase"] == "research", "当前不能推进")
    step(s, a, seal, contract=contract)


def _op_close_or_abort(s, a, seal, *, replay, now, contract, checking_archives):
    op = a["op"]
    if op == "close":
        _check_op(
            s,
            a,
            "file progress",
            "failure_modes prover_directives verifier_directives replace_directives" + (" failures" if contract >= 7 else ""),
            "research",
        )
    else:
        _check_op(s, a, "file reason", phases="research")
    r = s["active"]
    require(r, "没有待结算的轮次")
    if op == "close":
        require(set(r["steps"]) == set(expected_steps(r, contract=contract)), "本轮仍有未完成步骤")
        require(type(a["progress"]) is bool, "progress 须为布尔值")
        rep = a.get("replace_directives", False)
        require(type(rep) is bool, "replace_directives 须为布尔值")
        if contract >= 7:
            modes = close_failures(s, a, seal)
        else:
            modes = strings(a.get("failure_modes", []), "failure_modes")
        if modes or "failure_modes" in a:
            strings(modes, "failure_modes", 1)
            r["failure_modes"] = modes
            if contract >= 5:
                fledger = s.setdefault("failure_ledger", {})
                for m in modes:
                    fledger[m] = fledger.get(m, 0) + 1
        if "prover_directives" in a:
            s["directives"]["prover"] = _merge_directives(
                s["directives"]["prover"], a["prover_directives"], replace=rep, contract=contract
            )
        if "verifier_directives" in a:
            s["directives"]["verifier"] = _merge_directives(
                s["directives"]["verifier"], a["verifier_directives"], replace=rep, contract=contract
            )
    else:
        string(a["reason"], "reason")
    seal(a["file"])
    r.update(summary=a["file"], aborted=op == "abort")
    s["rounds"][r["id"]] = r
    s.update(active=None, stalled=0 if a.get("progress") else s["stalled"] + 1)
    if unresolved(s):
        suspend(s, "疑点已用完一轮，须补充材料后解除")


def _op_adapt(s, a, seal, *, replay, now, contract, checking_archives):
    _check_op(s, a, "", "prover verifier replace file", "research paused")
    require("prover" in a or "verifier" in a, "adapt 至少须提供 prover 或 verifier 指令之一")
    rep = a.get("replace", False)
    require(type(rep) is bool, "replace 须为布尔值")
    if "file" in a:
        seal(a["file"])
    if "prover" in a:
        s["directives"]["prover"] = _merge_directives(
            s["directives"]["prover"], a["prover"], replace=rep, contract=contract
        )
    if "verifier" in a:
        s["directives"]["verifier"] = _merge_directives(
            s["directives"]["verifier"], a["verifier"], replace=rep, contract=contract
        )


def _op_subgoal(s, a, seal, *, replay, now, contract, checking_archives):
    _check_op(
        s,
        a,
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
            kind = a.get("verification_kind", "implementation" if ev.startswith("X") else "mathematical")
            require(kind in ("literature", "mathematical", "numeric", "implementation"), "验证类别不明")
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
        if contract >= 12:
            from crypto_checks.proof_graph import revise_goal
            if status == "verified":
                pending = list(goal_inputs(goal))
                seen = set()
                while pending:
                    dep = pending.pop()
                    if dep in seen:
                        continue
                    seen.add(dep)
                    if not dep.startswith("G"):
                        valid(s, [dep], "SLXCD")
                        continue
                    parent = s["subgoals"][dep]
                    if parent["status"] != "superseded" or not parent.get("replacement"):
                        require(parent["status"] == "verified" and parent.get("locator"),
                                f"先验证上游子目标 {dep}")
                        valid(s, [parent["evidence"]], "SLCX")
                    pending.extend(goal_inputs(parent))
            revise_goal(s["subgoals"], gid, goal)
    s["subgoals"][gid] = goal


def _op_new_batch(s, a, seal, *, replay, now, contract, checking_archives):
    _check_op(s, a, "user", phases="research")
    string(a["user"], "user")
    require(s["used"] >= s["config"]["max_rounds"] and not s["active"], "原批次尚未完成")
    s.update(used=0, batch=s["batch"] + 1)


def _op_assertion(s, a, seal, *, replay, now, contract, checking_archives):
    _check_op(s, a, "id claim formula premises", phases="research")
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


def _op_register(s, a, seal, *, replay, now, contract, checking_archives):
    phase = s["phase"]
    kind = identifier(a.get("id"), "SLXCD")[0]
    if kind in ("S", "D"):
        require(phase in ("discover", "choose", "research", "paused"), f"当前阶段不能登记 {kind}")
    else:
        require(phase in ("research", "paused"), "须处于研究或补证阶段")
    if contract >= 4 and kind == "C" and "covers" in a:
        require(a["covers"] == [s["selection"]["commitment"]], "承诺文本与选题不符")
    register(s, a, seal, replay=replay, contract=contract)


def _op_source_review(s, a, seal, *, contract, **kwargs):
    from .sources import affected_claims, linked_sources
    require(contract >= 6, "补读复核需要 contract 6")
    _check_op(s, a, "source previous locator impact affected_claims report", phases="discover choose research paused")
    source, previous = a["source"], a["previous"]
    valid(s, [source], "S")
    require((previous, source) in linked_sources(s), "全文与摘要未绑定")
    string(a["locator"], "locator")
    require(a["impact"] in ("no_change", "partial_overlap", "requires_revision", "covered", "uncertain"),
            "未知补读结论")
    affected = affected_claims(s, previous, source)
    require(sorted(strings(a["affected_claims"], "affected_claims")) == affected, "受影响主张须完整列明")
    report = a["report"]
    reviewed(report, seal)
    reviews = s.setdefault("source_reviews", {})
    prior = reviews.get(source)
    if prior:
        old = set(prior["affected_claims"])
        require(prior["impact"] == "uncertain" or (
            prior["impact"] == "no_change" and set(affected) - old) or (
            prior["impact"] not in ("no_change", "uncertain") and not old.intersection(affected)
            and not affected_claims(s, previous) and (old or affected)),
            "已有确定结论，须升版或撤回受影响主张")
    excluded = claim_authors(s, affected) | evidence_authors(s, affected)
    excluded.update(s["nodes"][key]["novelty"]["context"] for key in affected
                    if "context" in s["nodes"][key]["novelty"])
    history = s.setdefault("source_review_history", [])
    excluded.update(r["report"]["context"] for r in history)
    excluded.update(n["author"] for n in s["nodes"].values() if n.get("author"))
    distinct([report], excluded)
    require(report["file"] not in {n["file"] for n in s["nodes"].values() if "file" in n}
            and all(report["file"] != r["report"]["file"] for r in reviews.values()), "补读报告须独立保存")
    history.append(a)
    reviews[source] = a


def _op_rerun(s, a, seal, *, replay, now, contract, checking_archives):
    _check_op(s, a, "id result script_digest", phases="research writing review ready")
    key = identifier(a["id"], "X")
    validate_rerun(s, key)
    require(a["result"]["id"] == key, "实验版本错误")
    s.setdefault("reruns", {})[key] = a["result"]
    if not a["result"]["ok"]:
        apply(s, dict(op="withdraw", id=key, reason="授权复跑失败"), seal, now=now, contract=contract)


def _op_withdraw(s, a, seal, *, replay, now, contract, checking_archives):
    _check_op(s, a, "id reason")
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
        s.pop("revision_base", None)
        for key in ("venue", "outline", "approval", "preflight"):
            s.pop(key, None)


def _op_retarget(s, a, seal, *, replay, now, contract, checking_archives):
    _check_op(s, a, "reason diff", phases="research writing review ready")
    string(a["reason"], "reason")
    seal(a["diff"])
    s.update(phase="research", writing=None, manuscript=None, final=None)


def _op_policy_refresh(s, a, seal, *, replay, now, contract, checking_archives):
    _check_op(s, a, "id venue date report", phases="ready")
    require(
        s.get("venue") and a["venue"] == s["venue"]["version"] and a["id"] == s["manuscript"],
        "稿件或规则版本不符",
    )
    require(a["date"] == now[:10], "复核须在交付当天完成")
    venue_policy(s["venue"]["policy"], now)
    reviewed(a["report"], seal)
    node = s["nodes"][a["id"]]
    excl = [node["author"], s["venue"]["author"]]
    if node["preflight"].get("editor"):
        excl.append(node["preflight"]["editor"])
    distinct([a["report"]], excl)
    require(a["report"]["file"] != s["final"]["policy_review"], "更新须保存新记录")
    s["policy_refresh"] = a


def _op_deadline_update(s, a, seal, *, replay, now, contract, checking_archives):
    _check_op(s, a, "venue deadline source report date", phases="research writing review")
    current = s.get("venue")
    require(
        current and current["version"] == a["venue"] and current["policy"]["kind"] not in ("internal", "target_draft"),
        "延期目标不匹配",
    )
    old = current["policy"]["deadline"]
    require(old != "rolling" and a["date"] == now[:10], "只允许当天核验的固定截止延期")
    policy = dict(current["policy"], deadline=a["deadline"])
    venue_policy(policy, now)
    require(datetime.fromisoformat(a["deadline"]) > datetime.fromisoformat(old), "非延期变化须 retarget")
    reviewed(a["report"], seal)
    distinct([a["report"]], [current["author"]])
    require(a["source"] != a["report"]["file"], "复核须独立")
    seal(a["source"])
    s["venue"] = dict(
        current, policy=policy, extensions=current.get("extensions", []) + [dict(a, previous=old)]
    )


def _op_venue_lock(s, a, seal, *, replay, now, contract, checking_archives):
    _check_op(
        s,
        a,
        "version claims policy file template candidates author report",
        "comparison profile",
        "research",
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
    if a["policy"]["kind"] == "target_draft":
        if contract >= 8:
            require(a["policy"]["rules"].get("ranking_version") == 2, "需新版贡献评估")
            evidence = a["policy"]["rules"]["evidence"]
            require(evidence.get("pages", 0) <= a["policy"]["pages"], "预计正文超过锁定页限")
            empirical = evidence["empirical"]
            if empirical in ("C", "AVX2", "hardware", "system"):
                kinds = {"hardware"} if empirical == "hardware" else {"wall_clock", "hardware"}
                require(any(k.startswith("X") and s["nodes"][k].get("experiment", {}).get("measurement") in kinds
                            and s.get("reruns", {}).get(k, {}).get("ok")
                            for k in _closure_deps(s, a["claims"])), "实测推荐缺少主张关联的已复跑测量")
        require(a["policy"]["rules"]["evidence"].get("claims") == a["claims"], "贡献证据须绑定锁定主张")
    if contract >= 4 and a["policy"]["kind"] not in ("internal", "target_draft"):
        submission_profile(a["policy"], a.get("profile"), now)
    if contract >= 4 and a["policy"]["kind"] == "internal":
        require(a["policy"].get("first_section", "Introduction") == "Introduction", "内部稿首节须为 Introduction")
    if contract >= 3 and history:
        prior = list(history.values())[-1]
        old_policy, new_policy = prior["policy"], a["policy"]
        changes = {
            k: dict(before=old_policy.get(k), after=new_policy.get(k))
            for k in sorted(old_policy.keys() | new_policy.keys())
            if old_policy.get(k) != new_policy.get(k)
        }
        if prior.get("profile") != a.get("profile"):
            changes["profile"] = dict(before=prior.get("profile"), after=a.get("profile"))
        if prior["template"] != a["template"]:
            changes["template"] = dict(before=prior["template"], after=a["template"])
        s.setdefault("policy_changes", {})[version] = dict(previous=prior["version"], changes=changes)
    if contract >= 3 and (a["policy"]["kind"] not in ("internal", "target_draft") or "comparison" in a):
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


def _op_outline(s, a, seal, *, replay, now, contract, checking_archives):
    venue = s["venue"]
    if contract >= 5:
        _check_op(s, a, "version venue file notation author sections", "analysis", "research")
    else:
        _check_op(s, a, "version venue file analysis notation author sections", phases="research")
    require(a["venue"] == venue["version"], "目标不匹配")
    versions = s.setdefault("outlines", {})
    version = string(a["version"], "version")
    require(version not in versions, "大纲版本重复")
    string(a["author"], "author")
    sealed_fields = ["file", "notation"] + (["analysis"] if "analysis" in a else [])
    for field in sealed_fields:
        seal(a[field])
    check_outline(a["sections"], venue, state=s if contract >= 3 else None)
    if contract >= 4:
        if venue["policy"]["kind"] not in ("internal", "target_draft"):
            require(venue.get("profile"), "旧目标须 retarget 后补齐政策")
        require(set(venue["claims"]) <= set(a["sections"][0]["claims"]), "引言遗漏贡献编号")
        require(len({a[f] for f in sealed_fields}) == len(sealed_fields), "大纲、范例分析和符号表须分开")
        for part in a["sections"]:
            valid(s, strings(part.get("references", []), "references"), "S")
    versions[version] = s["outline"] = a
    s.pop("approval", None)


def _op_outline_review(s, a, seal, *, replay, now, contract, checking_archives):
    _check_op(s, a, "version report approved", phases="research")
    outline = s.get("outline")
    require(outline and a["version"] == outline["version"] and not s.get("approval"), "大纲不匹配")
    reviewed(a["report"], seal)
    distinct([a["report"]], [outline["author"]])
    require(a["report"]["file"] != outline["file"] and type(a["approved"]) is bool, "无效审查")
    if contract >= 4:
        disallowed = {outline["notation"]}
        if outline.get("analysis"):
            disallowed.add(outline["analysis"])
        require(a["report"]["file"] not in disallowed, "不能复用设计材料")
    if a["approved"]:
        s["approval"] = a
    else:
        s.pop("outline")


def _op_write(s, a, seal, *, replay, now, contract, checking_archives):
    venue = s["venue"]
    _check_op(s, a, "claims target file", "venue outline", "research")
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
    require(all(s["nodes"][k]["topic"] == s["selection"]["topic"] for k in claims), "主张不属于当前选题")
    string(a["target"], "target")
    seal(a["file"])
    s.update(phase="writing", writing=a)


def _op_preflight(s, a, seal, *, replay, now, contract, checking_archives):
    venue = s["venue"]
    if contract >= 5:
        _check_op(
            s,
            a,
            "id source author pdf log mapping visual checked",
            "editor edits supplementary_evidence title_page diagnostics policy_check public_links responses"
            + (" visual_limit" if contract >= 9 else ""),
            "writing",
        )
    else:
        _check_op(
            s,
            a,
            "id source author pdf log mapping editor visual checked",
            "supplementary_evidence title_page diagnostics edits policy_check public_links",
            "writing",
        )
    if contract >= 9:
        meta = a.get("diagnostics", {})
        require(meta.get("visual_report") == a["visual"]["file"] and meta.get("visual_pdf") == a["pdf"],
                "视觉报告与稿件不匹配")
        pages = meta.get("checked_pages", [])
        required = meta.get("visual_priority_pages", [])
        require(re.fullmatch(r"[a-f0-9]{64}", meta.get("pdf_sha256", "")) and required
                and all(type(n) is int and 1 <= n <= meta["pages"] for n in pages)
                and {1, meta["pages"]} <= set(required) <= set(pages), "视觉检查记录无效")
        require(a["visual"]["file"] not in a["checked"] + [a["mapping"]], "视觉报告须单独保存")
        require(not any(n.get("preflight", {}).get("visual", {}).get("file") == a["visual"]["file"]
                        for n in s["nodes"].values()), "新稿须提交新视觉报告")
    if contract >= 8:
        diagnostics = a.get("diagnostics", {})
        require(diagnostics.get("template_audit") == 1 and isinstance(diagnostics.get("generated_files"), dict),
                "缺模板或自动表格复核")
    if contract >= 6:
        require(a.get("diagnostics", {}).get("claim_trace_version") == 1, "缺主张双向审计")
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
    require(("editor" in a) == ("edits" in a), "editor 与 edits 须成对提供或同时省略")
    has_editor = "editor" in a or "edits" in a
    if contract >= 3 and (contract < 5 or has_editor):
        edits = string(a.get("edits"), "edits")
        editor = string(a.get("editor"), "editor")
        require(
            edits not in a["checked"] + [a["visual"]["file"], a["mapping"]] and editor != a["author"],
            "编辑者或记录不独立",
        )
        seal(edits)
    if contract >= 3 and venue["policy"]["kind"] not in ("internal", "target_draft"):
        review = a.get("policy_check")
        fields(review, "file date venue")
        require(review["venue"] == venue["version"] and review["date"] == now[:10], "请复核当日政策与锁定版本")
        seal(review["file"])
    reviewed(a["visual"], seal)
    excl = [string(a["author"], "author")]
    if "editor" in a:
        excl.append(string(a["editor"], "editor"))
    distinct([a["visual"]], excl)
    for field in ("source", "pdf", "log", "mapping"):
        seal(a[field])
    for path in a["checked"]:
        seal(path)
    if "responses" in a:
        require(s["revisions"] and string(a["responses"], "responses").endswith("/responses.md"), "修订须使用独立匿名 responses.md")
        seal(a["responses"])
    s["preflight"] = a


def _op_manuscript(s, a, seal, *, replay, now, contract, checking_archives):
    venue = s["venue"]
    opt = "supplementary_evidence revision_diff carried_reviews" if contract >= 5 else "supplementary_evidence"
    _check_op(s, a, "id author pdf source", opt, "writing")
    if not replay:
        pre = s.get("preflight")
        require(
            pre
            and all(pre.get(k) == a.get(k) for k in ("id", "source", "pdf", "author", "supplementary_evidence")),
            "缺少匹配的预检",
        )
        if contract >= 3:
            if contract < 5:
                require(pre.get("edits"), "旧预检须重新完成编辑检查")
            if venue["policy"]["kind"] not in ("internal", "target_draft"):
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
    if contract >= 5 and "carried_reviews" in a:
        # Validate deterministic diff-based incremental review carry-over.
        rdiff = a.get("revision_diff")
        require(
            isinstance(rdiff, dict) and rdiff.get("math_or_cite_changed") is False,
            "仅当确定性技术差异为空时允许继承审稿结论",
        )
        prev_id = rdiff.get("previous_manuscript")
        if contract >= 6:
            require(prev_id == s.get("revision_base") and rdiff.get("category") in ("format_only", "prose_only")
                    and rdiff.get("review_reasons") == [], "差量未经确认或版本不匹配")
        prev_node = s["nodes"].get(prev_id)
        require(prev_node and not prev_node.get("withdrawn"), "前版稿件无效，无法继承审稿")
        prev_eff = effective_reviews(prev_node)
        eligible = set(rdiff.get("carry_over_eligible") or [])
        for role, item in a["carried_reviews"].items():
            require(role in eligible and role in ("correctness", "novelty"), f"角色 {role} 不可继承")
            require(
                role in prev_eff
                and prev_eff[role]["cleared"] is True
                and item.get("cleared") is True
                and item.get("carried_from") == prev_id
                and item.get("report") == prev_eff[role]["report"],
                f"继承审稿 {role} 与前版已通过记录不符",
            )
    publish_node(s, key, s["writing"]["claims"] + extra, dict(a, reviews={}))
    s.pop("revision_base", None)
    s.update(phase="review", manuscript=key)


def _op_review(s, a, seal, *, replay, now, contract, checking_archives):
    _check_op(s, a, "id role report cleared", "issues", "review")
    if not replay:
        issues = a.get("issues", [])
        require(isinstance(issues, list), "问题须为列表")
        seen = set()
        for issue in issues:
            fields(issue, "id location severity resolution")
            ikey = string(issue["id"], "id")
            require(ikey not in seen and issue["severity"] in ("major", "minor"), "问题编号或严重性错误")
            seen.add(ikey)
            string(issue["location"], "location")
            if issue["severity"] == "major" and a["cleared"]:
                string(issue["resolution"], "resolution")
        require(a["cleared"] or issues, "未放行须标注问题编号")
    require(a["id"] == s["manuscript"], "审稿版本不符")
    node = s["nodes"][a["id"]]
    reviews = node["reviews"]
    role = a["role"]
    require(role in REFEREES and role not in reviews, "角色无效或已提交", "E_REVIEW_ROLE", field="role")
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
        if node["preflight"].get("editor"):
            excluded.add(node["preflight"]["editor"])
        if contract >= 3:
            excluded.add(node["preflight"]["visual"]["context"])
    distinct([v["report"] for v in reviews.values()] + [a["report"]], excluded)
    if not replay:
        require(
            a["report"]["file"] not in node["preflight"]["checked"] + [node["preflight"]["visual"]["file"]],
            "审稿不能复用预检材料",
        )
    reviews[role] = a


def _op_finish(s, a, seal, *, replay, now, contract, checking_archives):
    venue = s["venue"]
    _check_op(
        s,
        a,
        "id checks report",
        "assessment packages disclosure policy_review summary responses policy_date archive_check ai_record",
        "review",
    )
    if contract >= 4 and not replay and not checking_archives:
        receipt = a.get("archive_check", {})
        require(
            receipt.get("ok") is True and set(receipt.get("sha256", {})) == {"internal", "anonymous"},
            "缺少实际解压检查",
        )
    if contract >= 4 and not replay and venue["policy"]["kind"] not in ("internal", "target_draft"):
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
            eligibility="internal-only" if venue["policy"]["kind"] == "internal" else (
                "target-draft-only" if venue["policy"]["kind"] == "target_draft" else "pending-human-review"),
        )
    require(a["id"] == s["manuscript"], "审计版本不符")
    node = s["nodes"][a["id"]]
    eff = effective_reviews(node) if contract >= 5 else node["reviews"]
    require(
        set(eff) == set(REFEREES[:3] if replay else REFEREES) and all(v["cleared"] for v in eff.values()),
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
        used_files.update(n["audit"]["report"]["file"] for n in s["nodes"].values() if n.get("audit"))
        require(a["report"]["file"] not in used_files, "不得沿用已有审稿或审计报告")
    excluded = {node["author"]} | (claim_authors(s, node["deps"]) if not replay else set())
    if not replay and contract >= 3:
        if contract >= 4:
            excluded.update(evidence_authors(s, node["deps"]))
        if node["preflight"].get("editor"):
            excluded.add(node["preflight"]["editor"])
        excluded.add(node["preflight"]["visual"]["context"])
        require(
            len({a[k] for k in ("summary", "disclosure", "policy_review", "responses")} | {a["report"]["file"]})
            == 5,
            "终审材料不可复用同一文件",
        )
    distinct([v["report"] for v in eff.values()] + [a["report"]], excluded)
    node["audit"] = a
    s.update(phase="ready", final=a)


def _op_revise(s, a, seal, *, replay, now, contract, checking_archives):
    _check_op(s, a, "reason", phases="review")
    string(a["reason"], "reason")
    if not replay and contract >= 3:
        eff = effective_reviews(s["nodes"][s["manuscript"]]) if contract >= 5 else s["nodes"][s["manuscript"]]["reviews"]
        require(
            all(review["cleared"] for role, review in eff.items() if role in ("correctness", "novelty")),
            "技术或覆盖问题须 reopen",
        )
    max_revisions = s["config"]["max_revisions"]
    require(s["revisions"] < max_revisions, f"{max_revisions} 次文字修订已用完，先暂停复盘或返回研究")
    if contract >= 6:
        s["revision_base"] = s["manuscript"]
    s.update(phase="writing", manuscript=None, revisions=s["revisions"] + 1)


def _op_reopen(s, a, seal, *, replay, now, contract, checking_archives):
    _check_op(s, a, "reason", "keep_plan", "writing review ready")
    require(type(a.get("keep_plan", False)) is bool, "keep_plan 须为布尔值")
    if a.get("keep_plan"):
        require(s.get("approval") and s.get("outline") and s.get("venue"), "没有已批准的计划")
    string(a["reason"], "reason")
    s.update(phase="research", writing=None, manuscript=None, final=None)


def _op_pause(s, a, seal, *, replay, now, contract, checking_archives):
    _check_op(s, a, "reason")
    suspend(s, string(a["reason"], "reason"))


def _op_resume(s, a, seal, *, replay, now, contract, checking_archives):
    _check_op(s, a, phases="paused")
    if not s["active"] and s["selection"]:
        require(not any(s["questions"][q]["round"] for q in unresolved(s)), "先解除已用额度的疑点")
    s.update(phase=s["pause"]["previous"], pause=None)


def _op_note(s, a, seal, *, replay, now, contract, checking_archives):
    _check_op(s, a, "text")
    s["note"] = string(a["text"], "text")


def _op_end(s, a, seal, *, replay, now, contract, checking_archives):
    _check_op(s, a, "reason")
    string(a["reason"], "reason")
    s.update(phase="ended", pause=None)


HANDLERS = {
    "scope": _op_scope,
    "research_map": _op_research_map,
    "topic_draft": _op_topic_draft,
    "significance": _op_significance,
    "offer": _op_offer,
    "select": _op_select,
    "reselect": _op_reselect,
    "issue": _op_issue,
    "resolve": _op_resolve,
    "task": _op_task,
    "task_renew": renew,
    "pack_expand": _op_pack_expand,
    "begin": _op_begin,
    "step": _op_step,
    "close": _op_close_or_abort,
    "abort": _op_close_or_abort,
    "adapt": _op_adapt,
    "subgoal": _op_subgoal,
    "new-batch": _op_new_batch,
    "assertion": _op_assertion,
    "register": _op_register,
    "source_review": _op_source_review,
    "failure_review": review_failure,
    "rerun": _op_rerun,
    "withdraw": _op_withdraw,
    "retarget": _op_retarget,
    "policy_refresh": _op_policy_refresh,
    "deadline_update": _op_deadline_update,
    "venue_lock": _op_venue_lock,
    "outline": _op_outline,
    "outline_review": _op_outline_review,
    "write": _op_write,
    "preflight": _op_preflight,
    "manuscript": _op_manuscript,
    "review": _op_review,
    "finish": _op_finish,
    "revise": _op_revise,
    "reopen": _op_reopen,
    "pause": _op_pause,
    "resume": _op_resume,
    "note": _op_note,
    "end": _op_end,
}


def apply(s, a, seal, *, replay=False, now=None, contract=CURRENT_CONTRACT, checking_archives=False):
    """Apply one event to a private state. Persist only after all checks pass."""
    require(isinstance(a, dict), "需要事件对象")
    op = string(a.get("op"), "op")
    require(s["phase"] != "ended" or op == "withdraw", "项目已终止")

    if not replay and op in ("begin", "subgoal", "issue", "assertion") and s.get("venue"):
        require(False, "已锁定投稿目标，研究变更前请先 retarget")
    if not replay and op in ("write", "manuscript", "finish", "outline", "outline_review", "preflight"):
        venue = s.get("venue")
        require(venue, "先锁定投稿目标")
        venue_policy(venue["policy"], now)
        if contract >= 4 and venue["policy"]["kind"] not in ("internal", "target_draft"):
            require(venue.get("profile"), "外投目标须补齐政策后重新锁定")
        gate = research_gate(s, venue["claims"], contract)
        require(gate["allowed"], "、".join(gate["blockers"]))
    if not replay and op in ("reopen", "select", "retarget", "reselect"):
        s.pop("revision_base", None)
        for key in ("venue", "outline", "approval", "preflight"):
            if op != "reopen" or not a.get("keep_plan") or key == "preflight":
                s.pop(key, None)

    handler = HANDLERS.get(op)
    require(handler is not None, f"未知操作 {op}")
    handler(s, a, seal, replay=replay, now=now, contract=contract, checking_archives=checking_archives)
