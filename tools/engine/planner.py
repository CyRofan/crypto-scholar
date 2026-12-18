"""Deterministic autonomous dispatch planner with fail-fast verification, on-demand summarizer, and incremental review."""

from checks import REFEREES, venue_policy

from .leases import CLOSED, expired
from .state import (
    CURRENT_CONTRACT,
    MISSING_COMMITMENT,
    PHASE,
    ROUTE_POOL,
    _active_nodes,
    _closure_deps,
    candidate_routes,
    cross_passed,
    discovery_coverage,
    effective_reviews,
    expected_steps,
    model_tier_for,
    policy_current,
    research_gate,
    route_proof_fatal,
    surviving_routes,
    task_usage,
    unresolved,
)


def _pack_cmd(name, role, **kwargs):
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


def _task(name, role, next_event, *, pack=True, **kwargs):
    item = {"role": role, "model_tier": model_tier_for(role, kwargs.get("referee_role")), "next_event": next_event}
    for k in ("round_id", "route", "target", "referee_role", "claim"):
        if kwargs.get(k) is not None:
            item["round" if k == "round_id" else k] = kwargs[k]
    if pack and role != "coordinator":
        item["pack_cmd"] = _pack_cmd(name, role, **kwargs)
    return item


def _plan_discover(s, base):
    name = s["project"]
    if not s.get("scope"):
        base.update(
            stage="need_scope",
            human_input_required=True,
            reason="尚未登记研究方向 scope，请先确认用户研究方向后提交 scope 事件",
        )
        return base
    # Token optimization: encourage research_map pruning when focus/references already narrow the scope.
    focused = bool((s["scope"] or {}).get("focus") or (s["scope"] or {}).get("references"))
    hint = (
        "（已指定细分方向/参考文献，建议先用 research_map 裁剪无关视角以减少无效探索）"
        if focused and not s.get("current_map")
        else ""
    )
    base.update(
        stage="discover_topics",
        autonomous_continue=True,
        reason="执行文献扫描与五层独立查新，生成候选课题后提交 offer 并停在用户选题" + hint,
        tasks=[
            *[
                _task(name, "scout", "register S / topic_draft", target=axis)
                for axis in ("problem", "construction", "theory", "engineering")
            ],
            {"role": "significance", "model_tier": model_tier_for("significance"), "note": "按题面独立评估价值并登记 significance"},
            {"role": "novelty", "model_tier": model_tier_for("novelty"), "note": "对每个候选课题在独立上下文执行五层查新，再交回选题员排序"},
        ],
    )
    return base


def _plan_active_round(s, base):
    name = s["project"]
    r = s["active"]
    rid = r["id"]
    steps = r["steps"]

    missing_drafts = [rt for rt in r["routes"] if f"{rt}.draft" not in steps]
    if missing_drafts:
        tasks = [
            _task(name, "researcher", f"step {rt}.draft", round_id=rid, route=rt, claim=r["routes"][rt])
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

    # Fail-fast gated verification (Contract 5):
    # Stage 1: run parallel proof verification on all candidate routes first.
    candidates = candidate_routes(r)
    proof_tasks = [
        _task(name, "proof", f"step {rt}.proof", round_id=rid, route=rt, claim=r["routes"][rt])
        for rt in candidates
        if f"{rt}.proof" not in steps
    ]
    ready = proof_tasks + [
        _task(name, "adversary", f"step {rt}.adversary", round_id=rid, route=rt, claim=r["routes"][rt])
        for rt in candidates
        if f"{rt}.proof" in steps and f"{rt}.adversary" not in steps and not route_proof_fatal(steps, rt)
    ]
    if ready:
        base.update(
            stage="round_verify", autonomous_continue=True, parallelizable=len(ready) > 1,
            reason=f"轮次 {rid} 并行验证已就绪路线，致命缺陷短路同路线反例审查",
            tasks=ready,
        )
        return base

    # Stage 3: cross-review ONLY if expected (i.e. at least 1 route survived proof + adversary).
    exp = expected_steps(r, contract=CURRENT_CONTRACT)
    if "cross" in exp and "cross" not in steps:
        survivors = surviving_routes(r)
        base.update(
            stage="round_cross",
            autonomous_continue=True,
            parallelizable=False,
            reason=f"轮次 {rid} 存活路线 {survivors} 通过单稿与反例检查，委派独立横向复核者审查共同盲点",
            tasks=[_task(name, "cross", "step cross", round_id=rid)],
        )
        return base

    # Stage 4: settle (ledger salvage + novelty on passing routes + advisor when needed).
    passing = [
        rt
        for rt in candidates
        if steps.get(f"{rt}.proof", {}).get("pass") is True
        and steps.get(f"{rt}.adversary", {}).get("pass") is True
        and cross_passed(steps, rt)
    ]
    settle_tasks = [_task(name, "ledger", "register L / D + subgoal", round_id=rid)]
    for rt in passing:
        settle_tasks.append(
            _task(
                name,
                "novelty",
                f"close -> register {r['routes'][rt]}",
                round_id=rid,
                route=rt,
                claim=r["routes"][rt],
            )
        )
    if len(passing) != len(r["routes"]) or unresolved(s) or s["stalled"]:
        settle_tasks.append(
            _task(
                name,
                "advisor",
                "close (含 failure_modes / prover_directives / verifier_directives)",
            )
        )
    base.update(
        stage="round_settle",
        autonomous_continue=True,
        parallelizable=len(settle_tasks) > 1,
        reason=f"轮次 {rid} 验证阶段结束（通过路线：{passing or '无，已短路跳过无效步骤'}），按任务表完成引理抢救、查新与必要诊断后结算 close",
        tasks=settle_tasks,
    )
    return base


def _plan_between_rounds(s, base):
    name = s["project"]
    cfg = s["config"]
    remaining = base["budget"]["remaining"]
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
            tasks=[{"role": "coordinator", "target": k, "next_event": "rerun"} for k in pending],
        )
        return base
    from .sources import obligations
    targets = set(s.get("venue", {}).get("claims", verified_claims))
    pending_sources = [row for row in obligations(s) if row["stage"] != "impact_resolved"
                       and targets.intersection(row["affected_claims"])]
    if pending_sources:
        base.update(stage="source_review", autonomous_continue=False, human_input_required=True,
                    reason="核心来源需补读或处理覆盖影响，暂停新增研究轮次",
                    tasks=[dict(role="coordinator", target=row["source"] or row["id"],
                                next_event="library-attach" if not row["source"] else "source_review",
                                impact=row["impact"]) for row in pending_sources])
        return base
    if verified_claims and base["research_gate"]["blockers"] == [MISSING_COMMITMENT]:
        base.update(
            stage="significance",
            autonomous_continue=True,
            reason=base["research_gate"]["blockers"][0],
            tasks=[_task(name, "significance", "significance", target=k) for k in verified_claims],
        )
        return base
    if base["research_gate"]["allowed"]:
        missing = [k for k in verified_claims if k not in s.get("significance", {})]
        if missing and not s.get("venue"):
            base.update(
                stage="significance",
                autonomous_continue=True,
                reason="独立评估主张价值",
                tasks=[_task(name, "significance", "significance", target=k) for k in missing],
            )
            return base
        if s.get("venue"):
            role = (
                "coordinator"
                if s.get("approval")
                else "outline_review"
                if s.get("outline")
                else "outline"
            )
            task = _task(name, role, "write" if role == "coordinator" else role)
            base.update(
                stage="ready_to_write" if role == "coordinator" else role,
                reason=task["next_event"],
                autonomous_continue=True,
                tasks=[task],
            )
            return base
        tasks = []
        if len(verified_claims) > 1:
            tasks.append(_task(name, "advisor", "比较多个已验证主张（假设/紧致度/参数成本）并选出最强组合"))
        tasks.append(_task(name, "venue", "venue_lock"))
        base.update(
            stage="venue_selection",
            autonomous_continue=True,
            reason=f"已获得通过独立验证与查新的主张 {verified_claims} 且无未完成子目标，可定位正式投稿目标并进入自动写作",
            tasks=tasks,
        )
        return base

    from .failures import current, paused_routes
    failures = current(s)
    paused = [key for key, row in failures.items() if row["paused"]]
    base["retry_requirements"] = {k: row["routes"] for k, row in failures.items()
                                  if max(row["routes"].values(), default=0) >= 2}
    available = [r for r in ROUTE_POOL[:cfg["max_routes"]] if r not in paused_routes(s)]
    pending = [k for k in paused if failures[k]["needs_review"]]
    if pending or not available:
        base.update(stage="failure_review", autonomous_continue=bool(pending),
                    parallelizable=len(pending) > 1, human_input_required=not pending,
                    reason="连续三次同因失败，先复盘。保持暂停时等待新依据或用户重选。",
                    tasks=[_task(name, "failure-reviewer", "failure_review", target=k) for k in pending])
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
    width = min(cfg["max_routes"], 1 + int(len(open_subgoals) > 1) + s["stalled"])
    base["suggested_routes"] = available[:width]
    if s["stalled"] >= 2:
        tasks.append(
            _task(
                name,
                "advisor",
                "提供 diagnosis 与可区分检验 test（连续无进展 >= 2 轮必填），否则评估是否终止或 reselect",
            )
        )

    # Smart on-demand summarizer: skip summarizer when deterministic ledger_cards already suffice.
    history_nodes = len(_active_nodes(s, "LXCD", topic=topic_id))
    light_history = (
        (s["total"] == 0 and width <= 2 and not unresolved(s))
        or (s["total"] <= 1 and history_nodes <= 4 and s["stalled"] == 0 and not unresolved(s))
    )
    if light_history:
        tasks.append(
            {
                "role": "coordinator",
                "next_event": "历史轻量，跳过摘要员直接 begin（研究员任务包自带确定性 ledger_cards）",
            }
        )
    else:
        tasks.append(
            _task(
                name,
                "summarizer",
                "为每条计划路线独立生成简报后调用 begin（含 briefs）",
                route=available[0],
            )
        )
    base.update(
        stage="plan_next_round",
        autonomous_continue=True,
        reason=f"剩余轮次额度 {remaining}/{cfg['max_rounds']}（最多 {cfg['max_routes']} 路线并行），先去重并检查参数，再按任务表准备 begin",
        tasks=tasks,
    )
    return base


def _plan_review(s, base):
    name = s["project"]
    cfg = s["config"]
    is_auto = cfg["mode"] == "autonomous"
    mid = s["manuscript"]
    node = s["nodes"][mid]
    eff = effective_reviews(node)
    missing_roles = [rrole for rrole in REFEREES if rrole not in eff]
    if missing_roles:
        tasks = [
            _task(name, "referee", f"review {mid} {rrole}", target=mid, referee_role=rrole)
            for rrole in missing_roles
        ]
        carried = sorted(node.get("carried_reviews") or {})
        note = f"（已按确定性技术零差异继承：{', '.join(carried)}）" if carried else ""
        base.update(
            stage="blind_review",
            autonomous_continue=True,
            parallelizable=len(tasks) > 1,
            reason=f"稿件 {mid} 并行委派独立盲审角色：{', '.join(missing_roles)}{note}",
            tasks=tasks,
        )
        return base

    uncleared = [rrole for rrole, rev in eff.items() if not rev["cleared"]]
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
                _task(name, "auditor", f"finish {mid}", target=mid),
            ],
        )
        return base

    can_revise = s["revisions"] < cfg["max_revisions"]
    technical = bool({"correctness", "novelty"}.intersection(uncleared))
    base.update(
        stage="triage_review",
        autonomous_continue=is_auto and (can_revise or technical),
        human_input_required=not (is_auto and (can_revise or technical)),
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


def _build_plan(s):
    """Return a deterministic, machine-readable autonomous dispatch plan for the current project state."""
    name = s["project"]
    phase = s["phase"]
    cfg = s["config"]
    mode = cfg["mode"]
    is_auto = mode == "autonomous"
    remaining = max(0, cfg["max_rounds"] - s["used"])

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
        return _plan_discover(s, base)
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
                tasks=[_task(name, "novelty", "resolve -> resume", target=s["selection"]["topic"])],
            )
            return base
        base.update(stage="paused", human_input_required=True, reason=f"项目已暂停：{reason}")
        return base
    if phase == "research":
        return _plan_active_round(s, base) if s["active"] else _plan_between_rounds(s, base)
    if phase in ("writing", "review") and not s.get("venue"):
        base.update(stage="legacy", reason="旧稿请 reopen 并补录目标与大纲", tasks=[], autonomous_continue=False)
        return base
    if phase == "writing":
        if s.get("preflight"):
            base.update(
                stage="freeze",
                reason="冻结预检稿",
                autonomous_continue=True,
                tasks=[{"role": "coordinator", "next_event": "manuscript"}],
            )
            return base
        base.update(
            stage="write_manuscript",
            autonomous_continue=True,
            reason="委派论文作者按正式目标模板撰写英文 LaTeX、建立主张映射并本地编译 PDF，完成后提交 preflight",
            tasks=[_task(name, "writer", "preflight")],
        )
        return base
    if phase == "review":
        return _plan_review(s, base)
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
    base.update(stage="ended", autonomous_continue=False, human_input_required=False, reason="项目已终止")
    return base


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
        and s["venue"]["policy"]["kind"] not in ("internal", "target_draft")
        and not s["venue"].get("profile")
        and s["phase"] in ("research", "writing", "review")
    ):
        plan.update(
            stage="retarget",
            reason="请重新核对投稿要求并补齐目标档案",
            tasks=[dict(role="coordinator", next_event="retarget")],
        )
    if s.get("venue") and s["phase"] in ("research", "writing", "review") and plan["stage"] not in ("retarget", "source_review"):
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
        and s["venue"]["policy"]["kind"] not in ("internal", "target_draft")
        and not policy_current(s, now)
    ):
        plan.update(
            stage="policy_refresh",
            reason="交付日复查政策",
            tasks=[dict(role="coordinator", next_event="policy_refresh")],
        )
    if now and plan["stage"] == "freeze":
        pre = s["preflight"]
        if (
            s["venue"]["policy"]["kind"] not in ("internal", "target_draft")
            and pre.get("policy_check", {}).get("date") != now[:10]
        ):
            plan.update(
                stage="preflight",
                reason="跨日政策复核",
                tasks=[dict(role="coordinator", next_event="preflight")],
            )
    live = {
        k: v
        for k, v in s.get("tasks", {}).items()
        if v["status"] not in CLOSED + ("committed",)
    }
    if s.get("tasks"):
        plan["reported_usage"] = task_usage(s)
    if live:
        plan["resume"] = {
            k: dict(
                request=v["request"],
                input_digest=v["input_digest"],
                lease_until=v.get("lease_until"),
                next_status="expired" if expired(v, now) else {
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
    if plan["stage"] == "plan_next_round" and not live and plan["budget"]["remaining"] > 0:
        from .shadow import advice
        plan["shadow"] = advice(s, plan)
    return plan
