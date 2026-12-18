"""Advisory only. Route letters are slots, never persistent research identities."""
from .efficiency import accounting
from .failures import current, paused_routes
from .state import ROUTE_POOL, cross_passed, goal_inputs, route_verified_locally


def shared_work(goals):
    """Only collapse branches waiting for the same actionable prerequisite."""
    waiting = {}
    ready = []
    for key, goal in goals.items():
        if goal["status"] != "open":
            continue
        pending = {k for k in goal_inputs(goal) if k in goals and goals[k]["status"] != "verified"}
        if not pending:
            ready.append(key)
        for dep in pending:
            waiting.setdefault(dep, []).append(key)
    shared = {k: sorted(v) for k, v in waiting.items() if k in ready and len(v) > 1}
    return shared, sorted(ready)


def advice(state, plan):
    topic = state["selection"]["topic"]
    slots = [r for r in ROUTE_POOL[:state["config"]["max_routes"]] if r not in paused_routes(state)]
    previous = [v for v in state["rounds"].values() if v["topic"] == topic]
    previous.sort(key=lambda v: int(v["id"][1:]))
    failures = current(state)
    shared, ready = shared_work(state["subgoals"])
    history = {}
    for slot in slots:
        rounds = [r for r in previous if slot in r["routes"]][-3:]
        ids = [r["id"] for r in rounds]
        claims = [r["routes"][slot] for r in rounds]
        evidence = [k for k in claims if k in state["nodes"] and not state["nodes"][k].get("withdrawn")]
        passed = sum(not r.get("aborted") and route_verified_locally(r["steps"], slot)
                     and cross_passed(r["steps"], slot) for r in rounds)
        tasks = [t for t in state.get("tasks", {}).values() if t.get("dispatched")
                 and t.get("round_id") in ids and t["request"].get("route") == slot]
        costs = accounting(tasks)
        costs["rounds_reported"] = sorted({t["round_id"] for t in tasks})
        risks = sorted(k for k, row in failures.items() if row["routes"].get(slot, 0) >= 2)
        action = "reassess" if risks else "continue" if evidence or passed else (
            "change_test" if len(ids) >= 2 else "explore")
        history[slot] = dict(rounds=ids, verified_rounds=passed, claims=evidence,
                             retry_reasons=risks, usage=costs, action=action)
    width = len(plan["suggested_routes"])
    reason = "baseline"
    comparable = {k: v["usage"]["total_tokens"] for k, v in history.items()
                  if v["usage"]["total_tokens"] is not None and len(v["rounds"]) >= 2
                  and set(v["usage"]["rounds_reported"]) == set(v["rounds"])}
    costly = [k for k, n in comparable.items() if history[k]["action"] != "continue"
              and any(0 < cost < n / 2 and history[j]["action"] == "continue"
                      and history[j]["rounds"] == history[k]["rounds"] for j, cost in comparable.items())]
    if state["stalled"] >= 2:
        width, reason = 1, "diagnostic_test_first"
    elif shared:
        width, reason = min(width, len(ready)), "shared_prerequisite"
    elif slots[width - 1] in costly:
        width, reason = max(1, width - 1), "review_cost_before_expansion"
    elif any(v["action"] == "continue" for v in history.values()):
        width, reason = min(width, 2), "consolidate_evidence"
    elif any(v["action"] in ("reassess", "change_test") for v in history.values()):
        width, reason = min(width + 1, len(slots)), "diversify"
    return dict(mode="shadow", baseline=plan["suggested_routes"][:], proposed=slots[:width],
                changed=slots[:width] != plan["suggested_routes"], reason=reason,
                shared=shared, history=history, costly=costly, paused=sorted(paused_routes(state)))
