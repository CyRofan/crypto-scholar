"""Workflow state model, constants, dependency graph helpers, ledger cards, and gate checks."""

import math
import re

from checks import (
    CRYPTO_FAILURE_MODES,
    FINAL,
    REFEREES,
    affected,
    fields,
    identifier,
    novelty,
    require,
    string,
    strings,
)

CURRENT_CONTRACT = 11
MAX_DIRECTIVES = 8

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
PERSPECTIVES = ("problem", "construction", "theory", "engineering")
MISSING_COMMITMENT = "须明确给出覆盖完整选题承诺的主张，或补做独立价值评估"

ROLE_PROMPTS = {
    "failure-reviewer": "prompts/verification/failure-reviewer.md",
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
    "visual-reviewer": "prompts/writing/visual-reviewer.md",
    "reproducer": "prompts/research/reproducer.md",
    "policy": "prompts/review/policy-reviewer.md",
    "outline": "prompts/writing/outline-designer.md",
    "outline_review": "prompts/review/outline-reviewer.md",
    "writer": "prompts/writing/writer.md",
    "referee": "prompts/review/referee.md",
    "auditor": "prompts/review/manuscript-auditor.md",
}

# Cost-aware model tier recommendations (host agent may map to its available model tiers).
MODEL_TIERS = {
    "failure-reviewer": "deep",
    "researcher": "deep",
    "proof": "deep",
    "adversary": "deep",
    "cross": "deep",
    "lemma": "deep",
    "novelty": "deep",
    "advisor": "deep",
    "scout": "standard",
    "experimenter": "standard",
    "venue": "standard",
    "outline": "standard",
    "writer": "deep",
    "auditor": "fast",
    "visual-reviewer": "fast",
    "reproducer": "fast",
    "summarizer": "fast",
    "ledger": "fast",
    "significance": "fast",
    "policy": "fast",
    "style": "fast",
    "editor": "fast",
    "outline_review": "fast",
}

REFEREE_MODEL_TIERS = {
    "correctness": "deep",
    "novelty": "deep",
    "fit": "fast",
    "writing": "standard",
}

# Concise domain-specific必查切片 injected inline into packets (avoids re-reading full 6KB docs).
PROFILE_CHECKLISTS = {
    "lattice": [
        "核对 LWE/MLWE/RLWE/SIS/NTRU 变体、环次数与 NTT 同余、范数口径",
        "统一离散高斯 σ 与 s = √(2π)·σ 口径，核验平滑参数 η_ε 与拒绝采样 M",
        "逐跳核算噪声与 Banaszczyk/精确卷积尾界，检验具体参数非平凡性",
    ],
    "public-key": [
        "核对群/域素性、子群余因子与 Pohlig-Hellman/配对嵌入度风险",
        "检验编码译码失败率、同源平滑性或代数求解复杂度口径",
    ],
    "symmetric": [
        "核对差分/线性/代数特征独立性、弱密钥与关联密钥前提",
        "验证数据/时间/内存复杂度严格优于穷举、生日界或海绵容量 c/2",
    ],
    "zk": [
        "核对完备性、知识提取器重绕/分叉损失与挑战域 Schwartz-Zippel 误差",
        "核验 FFT/FRI 2-adic 阶、折叠范数增长与多轮 Fiat-Shamir 乘子",
    ],
    "mpc-protocols": [
        "核对半诚实/恶意敌手、腐败门限 f < t ≤ n-f 与同步/异步容错界",
        "检查仿真器提取/重绕、延迟输出与 UC 并发可组合性",
    ],
    "fhe-advanced": [
        "核对噪声/精度增长、自举刷新界与重线性化/循环安全假设",
        "检查近似同态（如 CKKS）的 IND-CPA^D 泄露与明文空间约束",
    ],
    "implementation": [
        "核对泄露/故障模型假设、物理耦合（毛刺/过渡）与编译常量时间性",
        "要求可复现测试向量与环境固定口径",
    ],
    "foundations": [
        "核对预言机/黑盒边界、非一致敌手量词次序与 QROM O2H 平方根损失",
        "形式化证明须零 sorry/admit 占位并审查全部公理列表",
    ],
    "custom": [
        "严格落实 scope.checklists 中基于基线文献提炼的子方向必查项",
    ],
}


def model_tier_for(role, referee_role=None):
    if role == "referee":
        return REFEREE_MODEL_TIERS.get(referee_role, "deep")
    return MODEL_TIERS.get(role, "standard")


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


def route_proof_fatal(steps, route):
    proof = steps.get(f"{route}.proof")
    return bool(proof and proof.get("pass") is False and proof.get("fatal") is True)


def route_verified_locally(steps, route):
    """True if route passed both proof and adversary."""
    return (
        steps.get(f"{route}.proof", {}).get("pass") is True
        and steps.get(f"{route}.adversary", {}).get("pass") is True
    )


def surviving_routes(r):
    """Candidate routes that have not been rejected by proof or adversary."""
    steps = r.get("steps", {})
    out = []
    for route in candidate_routes(r):
        p = steps.get(f"{route}.proof")
        a = steps.get(f"{route}.adversary")
        if p is not None and p.get("pass") is False:
            continue
        if a is not None and a.get("pass") is False:
            continue
        out.append(route)
    return out


def cross_passed(steps, route):
    cross = steps.get("cross")
    if not cross:
        return False
    if "verdicts" in cross:
        return cross["verdicts"].get(route) is True
    return cross.get("pass") is True


def expected_steps(r, contract=4):
    """Return expected round steps. Under contract >= 5, supports fail-fast skipping of adversary & cross."""
    steps = r.get("steps", {})
    out = []
    candidates = []
    for route in r["routes"]:
        out.append(f"{route}.draft")
        draft = steps.get(f"{route}.draft")
        if draft and draft.get("status") == "dead_end":
            continue
        candidates.append(route)
        out.append(f"{route}.proof")
        if contract >= 5 and route_proof_fatal(steps, route):
            # Fail-fast: skip adversary when proof already identified a fatal flaw.
            continue
        out.append(f"{route}.adversary")

    if not candidates:
        return out

    if contract < 5:
        out.append("cross")
        return out

    # Contract >= 5: skip cross if all local proof/adversary steps finished and ZERO routes survived.
    local_done = all(lbl in steps for lbl in out)
    if local_done and not surviving_routes(r):
        return out
    out.append("cross")
    return out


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
        require(key in s["nodes"] and not s["nodes"][key].get("withdrawn"), f"依赖无效或未登记 {key}", "E_EVIDENCE_DEPENDENCY", field="deps", received=key)


def publish_node(s, key, deps, data):
    require(key not in s["nodes"], f"版本已使用 {key}")
    s["nodes"][key] = dict(data, deps=sorted(set(deps)))


def reviewed(report, seal):
    fields(report, "file context independent")
    require(report["independent"] is True, "需要独立审查")
    string(report["context"], "context")
    seal(report["file"])


def _merge_directives(current, additions, *, replace=False, contract=4):
    items = strings(additions, "directives", 1)
    if replace:
        merged = list(items)
    else:
        merged = list(current)
        for item in items:
            if item not in merged:
                merged.append(item)
    if contract >= 5 and len(merged) > MAX_DIRECTIVES:
        # Keep the most recent MAX_DIRECTIVES unique directives to prevent prompt bloat.
        merged = merged[-MAX_DIRECTIVES:]
    return merged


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


def profile_checklist_for(scope):
    """Build concise inline checklist sliced strictly for active profiles + user checklists."""
    if not scope:
        return []
    items = []
    for prof in scope.get("profiles") or []:
        for tip in PROFILE_CHECKLISTS.get(prof, ()):
            if tip not in items:
                items.append(tip)
    for custom in scope.get("checklists") or []:
        if custom not in items:
            items.append(custom)
    return items


def ledger_cards(s, kinds="SLXCD", topic=None):
    """Compact deterministic summary cards for active nodes (0-token memory distillation)."""
    cards = []
    for key, node in _active_nodes(s, kinds, topic=topic):
        card = {"id": key, "file": node.get("file") or node.get("pdf")}
        if node.get("deps"):
            card["deps"] = node["deps"]
        if key.startswith("S"):
            card["location"] = node.get("location")
        if node.get("summary"):
            card["summary"] = node["summary"]
        if key.startswith("D"):
            card["category"] = node.get("category")
            card["reopen_if"] = node.get("reopen_if")
            if node.get("modes"):
                card["modes"] = node["modes"]
        if node.get("crypto_contract"):
            cc = node["crypto_contract"]
            if node.get("applicability"):
                card["applicability"] = node["applicability"]
            card["contract"] = {
                "model": cc["model"],
                "assumptions": cc["assumptions"],
                "notion": cc["security_notion"],
                "bound": cc["bound_type"],
            }
        cards.append(card)
    return cards


def _domain_guides(scope, role):
    """Minimal role-scoped guide list to avoid repeating 15KB+ generic docs on every subagent call."""
    profiles = (scope or {}).get("profiles") or []
    if role in ("scout", "significance"):
        guides = ["docs/topic-selection.md"]
    elif role == "novelty":
        guides = ["docs/novelty-review.md"]
    elif role in ("researcher", "experimenter", "proof", "adversary", "cross", "lemma"):
        guides = ["docs/cryptography-verification.md"]
    elif role in ("venue", "policy", "outline", "outline_review", "writer", "referee", "auditor"):
        guides = ["docs/publication.md"]
    else:
        guides = ["docs/research-rounds.md"]
    if "lattice" in profiles and role in ("researcher", "experimenter", "proof", "adversary", "cross", "lemma"):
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
    for index, part in enumerate(sections):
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
        require(type(part["pages"]) is int and part["pages"] > 0, "pages 须为正整数",
                "E_OUTLINE_INVALID_PAGES", field=f"sections[{index}].pages", expected="positive integer",
                received=part["pages"] if type(part["pages"]) is float and math.isfinite(part["pages"])
                or type(part["pages"]) in (int, bool) else type(part["pages"]).__name__)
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


def research_gate(s, claims, contract=CURRENT_CONTRACT):
    errors = []
    topic = (s["selection"] or {}).get("topic")
    if not topic or not claims or s["active"] or unresolved(s):
        errors.append("需要当前主张、结算轮次并解除疑点")
    if contract >= 6:
        from .sources import blockers
        errors.extend(blockers(s, claims))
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
        "failure_review": ("failure-reviewer", "id", context.get("id")),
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
                failed=0, expired=0, cancelled=0, superseded=0,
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
                total_input_bytes=0,
                unique_input_bytes=0,
                expanded_input_bytes=0,
                expansions=0,
                input_tokens=None, output_tokens=None,
                input_tokens_reported=0, output_tokens_reported=0,
                pack_bytes=0,
                repeated_input_bytes=0,
            ),
        )
        group["tasks"] += 1
        group["retries"] += int(task["attempt"] > 1)
        group["failed"] += int(task["status"] in ("failed", "invalid"))
        if task["status"] in ("expired", "cancelled", "superseded"):
            group[task["status"]] += 1
        receipt = task.get("receipt", {})
        group["receipts"] += int(bool(receipt))
        group["dispatched"] += int(task.get("dispatched", False))
        group["pack_bytes"] += task.get("pack_bytes", 0)
        expansions = task.get("expansions", [])
        group["expansions"] += len(expansions)
        group["expanded_input_bytes"] += sum(row["size"] for row in expansions)
        resources = task.get("resources", {})
        inputs = [(sha, resources[sha]) for sha in task.get("resource_hashes", resources)]
        group["planned_input_bytes"] += sum(size for _, size in inputs)
        inputs.extend((row["sha256"], row["size"]) for row in expansions)
        for sha, size in inputs:
            group["total_input_bytes"] += size
            if sha in seen:
                group["repeated_input_bytes"] += size
            else:
                group["unique_input_bytes"] += size
            seen.add(sha)
        for field in ("seconds", "tokens", "cached_tokens", "reasoning_tokens", "input_tokens", "output_tokens"):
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


def effective_reviews(node):
    """Merge freshly submitted reviews with diff-verified carried-over reviews."""
    out = dict(node.get("carried_reviews") or {})
    out.update(node.get("reviews") or {})
    return out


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


__all__ = [
    "AUTONOMY_MODES",
    "CRYPTO_FAILURE_MODES",
    "CURRENT_CONTRACT",
    "DEAD_END_CATEGORIES",
    "FINAL",
    "MAX_DIRECTIVES",
    "MISSING_COMMITMENT",
    "MODEL_TIERS",
    "PERSPECTIVES",
    "PHASE",
    "PROFILE_CHECKLISTS",
    "REFEREES",
    "REFEREE_MODEL_TIERS",
    "ROLE_PROMPTS",
    "ROUTE_POOL",
    "SUBGOAL_STATUSES",
    "_active_nodes",
    "_closure_deps",
    "_domain_guides",
    "_merge_directives",
    "_recommended_tools",
    "_resolve_round",
    "_sanitized_scope",
    "_subgoals_view",
    "_topic_file",
    "candidate_routes",
    "check_cycles",
    "check_outline",
    "claim_authors",
    "cross_passed",
    "default_config",
    "discovery_coverage",
    "effective_reviews",
    "evidence_authors",
    "expected_steps",
    "goal_inputs",
    "initial",
    "ledger_cards",
    "model_tier_for",
    "outline_sources",
    "policy_current",
    "profile_checklist_for",
    "public_source",
    "publish_node",
    "question",
    "repair_scope",
    "research_gate",
    "reviewed",
    "route_proof_fatal",
    "route_verified_locally",
    "surviving_routes",
    "suspend",
    "task_usage",
    "unresolved",
    "valid",
    "validate_proposal",
    "validate_rerun",
    "withdraw",
]
