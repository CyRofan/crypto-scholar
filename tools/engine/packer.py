"""Role-scoped, context-pruned task packet builder with deterministic ledger cards and model-tier hints."""

from checks import FINAL, REFEREES, identifier, require, string

from .failures import failure_pack
from .state import (
    CURRENT_CONTRACT,
    MAX_DIRECTIVES,
    PERSPECTIVES,
    PHASE,
    ROLE_PROMPTS,
    _active_nodes,
    _closure_deps,
    _domain_guides,
    _recommended_tools,
    _resolve_round,
    _sanitized_scope,
    _subgoals_view,
    _topic_file,
    claim_authors,
    discovery_coverage,
    effective_reviews,
    evidence_authors,
    expected_steps,
    ledger_cards,
    model_tier_for,
    outline_sources,
    profile_checklist_for,
    public_source,
    surviving_routes,
    unresolved,
    valid,
)


def _add_file(packet, path):
    if path and path not in packet["allowed_files"]:
        packet["allowed_files"].append(path)


def _dead_ends_view(s, topic=None, *, include_files=True, packet=None):
    out = []
    for key, node in _active_nodes(s, "D", topic=topic):
        if include_files and packet is not None:
            _add_file(packet, node["file"])
        row = {
            "id": key,
            "category": node["category"],
            "summary": node["summary"],
            "reopen_if": node["reopen_if"],
            "modes": node.get("modes", []),
        }
        if include_files:
            row["file"] = node["file"]
        out.append(row)
    return out


def _prioritize_draft_deps(s, packet, r, drafts):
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
    for key in allowed:
        if key.startswith("X"):
            for field in ("script", "baseline_config"):
                _add_file(packet, s["nodes"][key].get("experiment", {}).get(field))
    if packet["scope"]:
        packet["scope"].pop("references", None)


def _pack_significance(s, packet, *, target, **kwargs):
    sel = s["selection"] or {}
    key = identifier(target, "TC")
    if key.startswith("T"):
        require(key in s.get("drafts", {}), "缺少题面")
        _add_file(packet, _topic_file(s, key))
        packet["excluded_contexts"] = [s["drafts"][key]["author"]]
    else:
        valid(s, [key], "C")
        for dep in _closure_deps(s, [key]):
            _add_file(packet, s["nodes"][dep]["file"])
        packet["excluded_contexts"] = sorted(claim_authors(s, [key]))
    packet["context"] = {"target": key, "commitment": sel.get("commitment")}
    return packet


def _pack_scout(s, packet, *, target, **kwargs):
    if target:
        require(
            target in s.get("research_maps", {}).get(s.get("current_map"), {}).get("axes", PERSPECTIVES),
            "未知或已排除视角",
        )
        packet["perspective"] = target
    sources = []
    for key, node in _active_nodes(s, "S"):
        if not public_source(s, key):
            continue
        _add_file(packet, node["file"])
        sources.append({"id": key, "file": node["file"], "location": node["location"]})
    dead_ends = _dead_ends_view(s, include_files=True, packet=packet)
    packet["forbidden"].extend(["other_unfrozen_drafts", "author_self_assessment"])
    packet["context"] = {
        "sources": sources,
        "dead_ends": dead_ends,
        "previous_topics": sorted(s["catalog"]),
        "coverage": discovery_coverage(s),
    }
    return packet


def _pack_summarizer(s, packet, *, route, **kwargs):
    sel = s["selection"] or {}
    topic_id = sel.get("topic")
    require(topic_id, "尚未选定课题")
    _add_file(packet, _topic_file(s, topic_id))
    for _, node in _active_nodes(s, "SLX"):
        _add_file(packet, node.get("file"))
    dead_ends = _dead_ends_view(s, topic=topic_id, include_files=True, packet=packet)
    past = [old for _, old in sorted(s["rounds"].items()) if old["topic"] == topic_id][-3:]
    rounds_view = []
    for old in past:
        _add_file(packet, old.get("summary"))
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
        "ledger_cards": ledger_cards(s, "SLXD", topic=topic_id),
        "dead_ends": dead_ends,
        "recent_rounds": rounds_view,
        "subgoals": _subgoals_view(s),
        "prover_directives": list(s["directives"]["prover"]),
    }
    return packet


def _pack_researcher(s, packet, *, round_id, route, **kwargs):
    sel = s["selection"] or {}
    r = _resolve_round(s, round_id)
    require(route in r["routes"], "researcher 须指定当前轮次的有效 --route")
    _add_file(packet, _topic_file(s, r["topic"]))
    brief_file = (r.get("briefs") or {}).get(route)
    if brief_file:
        # Token optimization: when an isolated route brief exists, avoid re-dumping all raw S/L/X/D files!
        # Provide compact deterministic ledger_cards instead so the researcher reads the brief + only what it needs.
        _add_file(packet, brief_file)
        dead_ends = _dead_ends_view(s, topic=r["topic"], include_files=False)
    else:
        for _, node in _active_nodes(s, "SLX"):
            _add_file(packet, node.get("file"))
        dead_ends = _dead_ends_view(s, topic=r["topic"], include_files=True, packet=packet)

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
        "ledger_cards": ledger_cards(s, "SLXD", topic=r["topic"]),
        "dead_ends": dead_ends,
        "subgoals": _subgoals_view(s),
        "prover_directives": list(s["directives"]["prover"]),
        "retry_differences": {key: value for key, value in r.get("differences", {}).items()
                              if route in s["failures"][key]["routes"]},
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


def _pack_experimenter(s, packet, *, round_id, route, target, **kwargs):
    sel = s["selection"] or {}
    topic_id = sel.get("topic")
    require(topic_id, "尚未选定课题")
    _add_file(packet, _topic_file(s, topic_id))
    target_info = {}
    if route:
        r = _resolve_round(s, round_id)
        require(route in r["routes"], "experimenter 须指定有效 --route")
        draft = r["steps"].get(f"{route}.draft")
        if draft:
            _add_file(packet, draft["file"])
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
            _add_file(packet, node.get("file"))
            for raw_path in node.get("raw", []):
                _add_file(packet, raw_path)
            target_info = {"id": target, "file": node.get("file")}
            if node.get("author"):
                packet["excluded_contexts"] = [node["author"]]
        else:
            _add_file(packet, string(target, "target"))
            target_info = {"file": target}
    for _, node in _active_nodes(s, "SLX"):
        _add_file(packet, node.get("file"))
    packet["context"] = {
        "topic": topic_id,
        "commitment": sel.get("commitment"),
        "target": target_info,
        "available_nodes": [k for k, _ in _active_nodes(s, "SLX")],
        "subgoals": _subgoals_view(s),
    }
    return packet


def _pack_proof_or_adversary(s, packet, *, role, round_id, route, **kwargs):
    sel = s["selection"] or {}
    r = _resolve_round(s, round_id)
    require(route in r["routes"], f"{role} 须指定有效 --route")
    draft = r["steps"].get(f"{route}.draft")
    require(draft, f"路线 {route} 尚未提交草稿")
    _add_file(packet, draft["file"])
    _add_file(packet, _topic_file(s, r["topic"]))
    for _, node in _active_nodes(s, "SLX"):
        _add_file(packet, node.get("file"))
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
        "draft_precheck": draft.get("precheck"),
        "allowed_deps": [k for k, _ in _active_nodes(s, "SLX")],
        "verifier_directives": list(s["directives"]["verifier"]),
    }
    _prioritize_draft_deps(s, packet, r, [draft])
    return packet


def _pack_cross(s, packet, *, round_id, **kwargs):
    sel = s["selection"] or {}
    r = _resolve_round(s, round_id)
    survivors = set(surviving_routes(r))
    candidates = {}
    dead_routes = []
    rejected_routes = []
    for rt in r["routes"]:
        draft = r["steps"].get(f"{rt}.draft")
        require(draft, f"路线 {rt} 尚未提交草稿")
        if draft.get("status") == "dead_end":
            dead_routes.append(rt)
        elif survivors and rt not in survivors:
            # Skip already-rejected routes in cross-review to save tokens!
            rejected_routes.append(rt)
        else:
            _add_file(packet, draft["file"])
            candidates[rt] = {"claim": r["routes"][rt], "file": draft["file"]}
    require(candidates, "本轮无候选路线，无需横向复核")
    _add_file(packet, _topic_file(s, r["topic"]))
    for _, node in _active_nodes(s, "SLX"):
        _add_file(packet, node.get("file"))
    packet["forbidden"].extend(["single_draft_proof_reports", "adversary_reports", "author_confidence"])
    packet["excluded_contexts"] = sorted({v["context"] for v in r["steps"].values()})
    packet["context"] = {
        "topic": r["topic"],
        "commitment": sel.get("commitment"),
        "round": r["id"],
        "candidate_drafts": candidates,
        "dead_end_routes": dead_routes,
        "rejected_routes": rejected_routes,
        "allowed_deps": [k for k, _ in _active_nodes(s, "SLX")],
        "verifier_directives": list(s["directives"]["verifier"]),
    }
    _prioritize_draft_deps(s, packet, r, [r["steps"][rt + ".draft"] for rt in candidates])
    return packet


def _pack_ledger(s, packet, *, round_id, **kwargs):
    sel = s["selection"] or {}
    topic_id = sel.get("topic")
    if round_id or s["active"]:
        r = _resolve_round(s, round_id)
    else:
        past = [old for _, old in sorted(s["rounds"].items()) if old["topic"] == topic_id]
        require(past, "尚无已执行轮次可供账本审计")
        r = past[-1]
    for v in r["steps"].values():
        _add_file(packet, v.get("file"))
    if r.get("summary"):
        _add_file(packet, r["summary"])
    packet["context"] = {
        "topic": r["topic"],
        "round": r["id"],
        "routes": r["routes"],
        "steps": {
            k: {
                "file": v.get("file"),
                "status": v.get("status"),
                "pass": v.get("pass"),
                "fatal": v.get("fatal"),
                "verdicts": v.get("verdicts"),
                "context": v.get("context"),
            }
            for k, v in r["steps"].items()
        },
        "existing_nodes": [k for k, _ in _active_nodes(s, "SLXCD", topic=r["topic"])],
        "ledger_cards": ledger_cards(s, "SLXCD", topic=r["topic"]),
        "subgoals": _subgoals_view(s),
    }
    return packet


def _pack_novelty(s, packet, *, round_id, route, target, **kwargs):
    excluded = set()
    target_info = {}
    if route:
        r = _resolve_round(s, round_id)
        require(route in r["routes"], "无效 --route")
        require(not s["nodes"].get(r["routes"][route], {}).get("withdrawn"), "主张已撤回")
        draft = r["steps"].get(f"{route}.draft")
        require(draft, f"路线 {route} 尚未提交草稿")
        _add_file(packet, draft["file"])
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
            _add_file(packet, tfile)
            target_info = {"kind": "topic", "id": target, "file": tfile}
        else:
            identifier(target, "C")
            node = s["nodes"].get(target)
            require(not node or not node.get("withdrawn"), "主张已撤回")
            if node:
                _add_file(packet, node["file"])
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
                _add_file(packet, draft["file"])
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
        _add_file(packet, node["file"])
        sources.append({"id": key, "file": node["file"], "location": node["location"]})
    packet["forbidden"].extend(
        ["topic_scores", "author_novelty_assessment", "step_reviews", "other_referee_reports"]
    )
    packet["excluded_contexts"] = sorted(excluded)
    packet["context"] = {"target": target_info, "sources": sources}
    return packet


def _pack_advisor(s, packet, **kwargs):
    sel = s["selection"] or {}
    topic_id = sel.get("topic")
    require(topic_id, "尚未选定课题")
    past = [old for _, old in sorted(s["rounds"].items()) if old["topic"] == topic_id][-3:]
    active = s["active"]
    if active and set(active["steps"]) == set(expected_steps(active, contract=CURRENT_CONTRACT)):
        past.append(active)
        for item in active["steps"].values():
            _add_file(packet, item["file"])
        packet["excluded_contexts"] = sorted({v["context"] for v in active["steps"].values()})
    if not active:
        for _, node in _active_nodes(s, "C", topic=topic_id):
            _add_file(packet, node["file"])
    rounds_view = []
    for old in past:
        _add_file(packet, old.get("summary"))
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
    dead_ends = _dead_ends_view(s, topic=topic_id, include_files=False)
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
        "failure_ledger": dict(s.get("failure_ledger") or {}),
        "verified_nodes": [k for k, _ in _active_nodes(s, "LXC", topic=topic_id)],
        "ledger_cards": ledger_cards(s, "LXC", topic=topic_id),
        "subgoals": _subgoals_view(s),
        "max_directives": MAX_DIRECTIVES,
        "directives": {
            "prover": list(s["directives"]["prover"]),
            "verifier": list(s["directives"]["verifier"]),
        },
    }
    return packet


def _pack_venue(s, packet, **kwargs):
    sel = s["selection"] or {}
    topic_id = sel.get("topic")
    require(topic_id, "尚未选定课题")
    claims = [k for k, _ in _active_nodes(s, "C", topic=topic_id)]
    require(claims, "尚无已登记的有效主张可供正式投稿定位")
    _add_file(packet, _topic_file(s, topic_id))
    for cid in claims:
        _add_file(packet, s["nodes"][cid].get("file"))
    packet["context"] = {
        "topic": topic_id,
        "commitment": sel.get("commitment"),
        "provisional_target": sel.get("target"),
        "claims": claims,
        "ledger_cards": ledger_cards(s, "CLX", topic=topic_id),
    }
    return packet


def _pack_policy(s, packet, *, target, **kwargs):
    sel = s["selection"] or {}
    topic_id = sel.get("topic")
    require(topic_id and target, "请指定政策快照文件")
    _add_file(packet, target)
    packet["context"] = {"topic": topic_id, "constraints": sel["target"]}
    return packet


def _attach_venue_meta(s, packet, *, include_venue_files=True, include_outline_files=True):
    venue = s.get("venue")
    if not venue:
        return
    packet["policy"] = venue["policy"]
    if venue.get("profile"):
        packet["profile"] = venue["profile"]
    packet["venue_version"] = venue["version"]
    if include_venue_files:
        for update in venue.get("extensions", []):
            _add_file(packet, update["source"])
        _add_file(packet, venue["file"])
        _add_file(packet, venue["template"])
    if s.get("outline"):
        packet["outline_version"] = s["outline"]["version"]
        if include_outline_files:
            for field in ("file", "analysis", "notation"):
                _add_file(packet, s["outline"].get(field))
            for key in outline_sources(s["outline"]):
                _add_file(packet, s["nodes"][key]["file"])


def _pack_editor(s, packet, *, target, **kwargs):
    _attach_venue_meta(s, packet, include_venue_files=False, include_outline_files=True)
    require(s["phase"] == "writing" and target and target.endswith(".tex"), "指定本版源码")
    _add_file(packet, target)
    packet["context"] = {
        "source": target,
        "claims": s["writing"]["claims"],
        "sections": s["outline"]["sections"],
    }
    return packet


def _pack_mechanical(s, packet, *, role, target, **kwargs):
    if role == "visual-reviewer":
        require(s["phase"] == "writing" and target and target.lower().endswith(".pdf"), "指定本版 PDF")
        _add_file(packet, target)
        packet["context"] = dict(pdf=target, page_limit=s["venue"]["policy"]["pages"])
    else:
        key = identifier(target, "X")
        node = s["nodes"].get(key)
        require(node and not node.get("withdrawn") and node.get("experiment"), "缺有效复跑入口")
        for field in ("script", "input", "output"):
            _add_file(packet, node["experiment"][field])
        _add_file(packet, node["experiment"].get("baseline_config"))
        packet["context"] = dict(id=key, experiment=node["experiment"])
        packet["excluded_contexts"] = [node["author"]]
    packet["scope"] = None
    packet["profile_checklist"] = []
    packet["domain_guides"] = []
    return packet


def _pack_design(s, packet, *, role, **kwargs):
    _attach_venue_meta(s, packet, include_venue_files=True, include_outline_files=True)
    require(s.get("venue"), "需要锁定目标")
    packet["context"] = {"claims": s["venue"]["claims"], "venue": s["venue"]["version"]}
    for dep in _closure_deps(s, s["venue"]["claims"]):
        _add_file(packet, s["nodes"][dep]["file"])
    if role == "outline_review":
        require(s.get("outline"), "缺大纲")
        packet["excluded_contexts"] = [s["outline"]["author"]]
        packet["context"]["sections"] = s["outline"]["sections"]
    return packet


def _pack_writer(s, packet, **kwargs):
    sel = s["selection"] or {}
    topic_id = sel.get("topic")
    _attach_venue_meta(s, packet, include_venue_files=True, include_outline_files=True)
    require(s["phase"] == "writing" and s.get("approval"), "请先批准大纲并进入写作")
    require(topic_id, "尚未选定课题")
    require(s["writing"], "请先通过 write 锁定主张与正式投稿目标")
    _add_file(packet, s["writing"]["file"])
    claims = s["writing"]["claims"]
    dep_ids = _closure_deps(s, claims)
    protocols = {}
    for dep in dep_ids:
        node = s["nodes"][dep]
        _add_file(packet, node.get("file"))
        exp = node.get("experiment", {})
        if exp.get("measurement"):
            protocols[dep] = {k: exp[k] for k in ("measurement", "metric", "unit", "aggregation", "repetitions")}
            _add_file(packet, exp["baseline_config"])
            _add_file(packet, exp["output"])

    prior_reviews = []
    previous = None
    # On revision, attach ONLY the latest matching manuscript + its reviews (avoid re-sending M01..Mk history!).
    if s.get("revision_base"):
        for mid, node in reversed(s["nodes"].items()):
            if mid == s["revision_base"] and not node.get("withdrawn"):
                if (
                    node.get("reviews")
                    and node.get("venue") == s["writing"].get("venue")
                    and {k for k in node["deps"] if k.startswith("C")} == set(claims)
                ):
                    previous = {"id": mid, "source": node["source"]}
                    _add_file(packet, node["source"])
                    for rrole, rev in sorted(effective_reviews(node).items()):
                        _add_file(packet, rev["report"]["file"])
                        prior_reviews.append(
                            {
                                "manuscript": mid,
                                "role": rrole,
                                "cleared": rev["cleared"],
                                "file": rev["report"]["file"],
                            }
                        )
                break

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
        "experiment_protocols": protocols,
        "prior_reviews": prior_reviews,
        "revision_base": previous,
    }
    return packet


def _pack_referee_or_auditor(s, packet, *, role, target, referee_role, **kwargs):
    sel = s["selection"] or {}
    topic_id = sel.get("topic")
    mid = target or s["manuscript"]
    require(mid and mid in s["nodes"] and mid.startswith("M"), "缺少有效稿件版本")
    node = s["nodes"][mid]
    require(not node.get("withdrawn"), f"稿件已撤回 {mid}")

    # Role-sliced venue & outline metadata (massive token savings for fit/writing/correctness/novelty).
    if role == "auditor":
        _attach_venue_meta(s, packet, include_venue_files=True, include_outline_files=True)
    elif referee_role == "fit":
        _attach_venue_meta(s, packet, include_venue_files=True, include_outline_files=False)
    elif referee_role == "writing":
        _attach_venue_meta(s, packet, include_venue_files=False, include_outline_files=False)
        if s.get("outline"):
            _add_file(packet, s["outline"].get("file"))
            _add_file(packet, s["outline"].get("notation"))
    else:  # correctness / novelty / unspecified referee
        _attach_venue_meta(s, packet, include_venue_files=False, include_outline_files=False)

    if role == "auditor" or referee_role == "novelty":
        for source, review in s.get("source_reviews", {}).items():
            if set(review["affected_claims"]).intersection(node["deps"]) and public_source(s, source):
                _add_file(packet, s["nodes"][source]["file"])
                if role == "auditor":
                    _add_file(packet, review["report"]["file"])
    if referee_role != "fit":
        _add_file(packet, node["pdf"])
    _add_file(packet, node["source"])
    if s["writing"] and (role == "auditor" or referee_role == "fit"):
        _add_file(packet, s["writing"]["file"])

    dep_ids = _closure_deps(s, node["deps"])
    for dep in dep_ids:
        item = s["nodes"][dep]
        if role == "auditor":
            _add_file(packet, item.get("file"))
        elif referee_role == "correctness" and dep[0] in "CLX":
            if dep.startswith("C"):
                steps = s["rounds"].get(item.get("round"), {}).get("steps", {})
                _add_file(packet, steps.get(item.get("route", "") + ".proof", {}).get("file"))
            _add_file(packet, item.get("file"))
        elif referee_role == "novelty" and dep[0] in "CS":
            if dep[0] == "C" or public_source(s, dep):
                _add_file(packet, item.get("file"))
        elif referee_role is None:
            _add_file(packet, item.get("file"))
        if dep.startswith("X") and (role == "auditor" or referee_role == "correctness"):
            for path in item["raw"]:
                _add_file(packet, path)
            for field in ("script", "input", "output", "baseline_config"):
                _add_file(packet, item.get("experiment", {}).get(field))
            _add_file(packet, item["reproduction"]["file"])

    excluded = (
        {node["author"]}
        | claim_authors(s, node["deps"])
        | evidence_authors(s, node["deps"])
        | {v["report"]["context"] for v in effective_reviews(node).values()}
    )
    for other in s["nodes"].values():
        excluded.update(r["report"]["context"] for r in other.get("reviews", {}).values())
    if "preflight" in node:
        if node["preflight"].get("editor"):
            excluded.add(node["preflight"]["editor"])
        excluded.add(node["preflight"]["visual"]["context"])
        for path in node["preflight"]["checked"]:
            if role == "auditor":
                _add_file(packet, path)
            elif referee_role != "fit" and path.lower().endswith(
                (".tex", ".bib")
            ):
                _add_file(packet, path)
        if role == "auditor":
            _add_file(packet, node["preflight"]["mapping"])
            _add_file(packet, node["preflight"]["visual"]["file"])
    packet["excluded_contexts"] = sorted(excluded)

    if role == "referee":
        if referee_role is not None:
            require(referee_role in REFEREES, f"无效审稿角色 {referee_role}")
            require(referee_role not in effective_reviews(node), f"角色已提交审稿 {referee_role}")
        packet["forbidden"].extend(
            ["other_referee_reports", "previous_manuscript_reviews", "final_audit_reports", "author_self_assessment"]
        )
        ctx = {
            "manuscript": mid,
            "referee_role": referee_role,
            "target_venue": (s["writing"] or {}).get("target"),
            "claims": [k for k in node["deps"] if k.startswith("C")],
        }
        if referee_role not in ("fit", "writing"):
            ctx["active_deps"] = dep_ids
            cards = ledger_cards(s, "CLX" if referee_role == "correctness" else "CS", topic=topic_id)
            ctx["ledger_cards"] = [card for card in cards if card["id"] in dep_ids]
        else:
            packet["scope"] = None
            packet["profile_checklist"] = []
            packet["domain_guides"] = []
        if node.get("revision_diff"):
            ctx["revision_diff"] = node["revision_diff"]
            if node["preflight"].get("responses"):
                ctx["responses"] = node["preflight"]["responses"]
                _add_file(packet, ctx["responses"])
        packet["context"] = ctx
    else:
        eff = effective_reviews(node)
        for rev in eff.values():
            _add_file(packet, rev["report"]["file"])
        if node.get("preflight", {}).get("responses"):
            _add_file(packet, node["preflight"]["responses"])
        packet["context"] = {
            "manuscript": mid,
            "target_venue": (s["writing"] or {}).get("target"),
            "claims": [k for k in node["deps"] if k.startswith("C")],
            "active_deps": dep_ids,
            "reviews_submitted": {
                k: {
                    "cleared": v["cleared"],
                    "file": v["report"]["file"],
                    "carried_from": v.get("carried_from"),
                }
                for k, v in eff.items()
            },
            "revision_diff": node.get("revision_diff"),
            "required_checks": list(FINAL),
        }
        packet["context"]["primary_inputs"] = [node["pdf"], node["source"]]
        if node.get("preflight"):
            packet["context"]["primary_inputs"].append(node["preflight"]["mapping"])
    diagnostics = node.get("preflight", {}).get("diagnostics", {})
    packet["context"]["summary"] = {k: diagnostics[k] for k in
        ("pages", "counted_pages", "pdf_author_clear", "warning_count", "citations", "labels") if k in diagnostics}
    if role == "auditor":
        packet["context"]["summary"].update({k:diagnostics[k] for k in
            ("coverage", "visual_coverage", "visual_priority_pages", "checked_pages", "pdf_sha256") if k in diagnostics})
    if role == "auditor" or referee_role == "correctness":
        packet["context"]["reruns"] = {
            dep: dict(ok=v["ok"], actual=v.get("actual")) for dep, v in s.get("reruns", {}).items() if dep in dep_ids
        }
    return packet


def _pack_lemma(s, packet, *, target, **kwargs):
    excluded = set()
    target_info = {}
    if target:
        if target in s["nodes"] and target.startswith("L"):
            lnode = s["nodes"][target]
            require(not lnode.get("withdrawn"), f"引理已撤回 {target}")
            _add_file(packet, lnode["file"])
            excluded.add(lnode["author"])
            excluded.add(lnode["verification"]["context"])
            target_info = {"id": target, "file": lnode["file"], "deps": lnode["deps"]}
        else:
            _add_file(packet, string(target, "target"))
            target_info = {"file": target}
    deps = _closure_deps(s, target_info.get("deps", []))
    for dep in deps:
        node = s["nodes"][dep]
        require(dep[0] in "SL" and node.get("kind", "public") == "public", f"禁用前提 {dep}")
        _add_file(packet, node["file"])
    packet["forbidden"].extend(["parent_draft_conclusion", "author_confidence", "other_step_reviews"])
    packet["excluded_contexts"] = sorted(excluded)
    packet["context"] = {
        "target": target_info,
        "allowed_deps": deps,
        "verifier_directives": list(s["directives"]["verifier"]),
    }
    return packet


PACK_BUILDERS = {
    "failure-reviewer": failure_pack,
    "significance": _pack_significance,
    "scout": _pack_scout,
    "summarizer": _pack_summarizer,
    "researcher": _pack_researcher,
    "experimenter": _pack_experimenter,
    "proof": _pack_proof_or_adversary,
    "adversary": _pack_proof_or_adversary,
    "cross": _pack_cross,
    "ledger": _pack_ledger,
    "novelty": _pack_novelty,
    "advisor": _pack_advisor,
    "venue": _pack_venue,
    "policy": _pack_policy,
    "editor": _pack_editor,
    "visual-reviewer": _pack_mechanical,
    "reproducer": _pack_mechanical,
    "style": _pack_design,
    "outline": _pack_design,
    "outline_review": _pack_design,
    "writer": _pack_writer,
    "referee": _pack_referee_or_auditor,
    "auditor": _pack_referee_or_auditor,
    "lemma": _pack_lemma,
}


def build_pack(s, role, *, round_id=None, route=None, target=None, referee_role=None):
    """Build a sanitized, role-scoped, context-pruned task packet."""
    require(role in ROLE_PROMPTS, f"不支持的角色 {role}，可选 {sorted(ROLE_PROMPTS)}")
    packet = {
        "role": role,
        "model_tier": model_tier_for(role, referee_role),
        "prompt": ROLE_PROMPTS[role],
        "project": s["project"],
        "phase": PHASE[s["phase"]],
        "scope": _sanitized_scope(s.get("scope")),
        "profile_checklist": profile_checklist_for(s.get("scope")),
        "domain_guides": _domain_guides(s.get("scope"), role),
        "recommended_tools": _recommended_tools(s.get("scope"), role),
        "allowed_files": [],
        "forbidden": ["note"],
        "excluded_contexts": [],
        "context": {},
    }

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

    builder = PACK_BUILDERS[role]
    return builder(
        s,
        packet,
        role=role,
        round_id=round_id,
        route=route,
        target=target,
        referee_role=referee_role,
    )


def deferred_paths(packet):
    """Partition only after full role isolation and evidence checks."""
    ctx = packet["context"]
    role = packet["role"]
    if role == "auditor":
        primary = set(ctx["primary_inputs"])
        return [name for name in packet["allowed_files"] if name not in primary]
    if role == "summarizer":
        evidence = {card["file"] for card in ctx["ledger_cards"]}
        return [name for name in packet["allowed_files"] if name in evidence]
    if role == "referee" and ctx.get("referee_role") == "writing":
        return [name for name in packet["allowed_files"] if name.lower().endswith(".bib")]
    return []
