"""Structural proof obligations. Edges point from a result to its premises."""
from graphlib import CycleError, TopologicalSorter

from .assumption_registry import audit_assumptions


def inputs(goal):
    return set(goal.get("depends_on", ())) | {
        goal[k] for k in ("replacement", "evidence") if goal.get(k)
    }


def impact(edges, seeds):
    reverse = {}
    for key, deps in edges.items():
        for dep in deps:
            reverse.setdefault(dep, set()).add(key)
    seen = set(seeds)
    todo = list(seen)
    while todo:
        for key in reverse.get(todo.pop(), ()):
            if key not in seen:
                seen.add(key)
                todo.append(key)
    return sorted(seen)


def revise_goal(goals, key, goal):
    """Reopen dependents only when the proof basis changes."""
    old = goals.get(key)
    fields = ("status", "evidence", "locator", "verification_kind", "replacement")
    if not old or (inputs(old) == inputs(goal) and all(old.get(f) == goal.get(f) for f in fields)):
        return
    for child in impact({k: inputs(v) for k, v in goals.items()}, [key]):
        if child != key and goals[child]["status"] == "verified":
            goals[child].update(status="open", reopened_by=dict(source=key, reason="上游证明依据变化"))
            for field in ("evidence", "locator", "verification_kind"):
                goals[child].pop(field, None)


def proof_graph(state, seeds=()):
    goals, nodes = state["subgoals"], state["nodes"]
    edges = {k: sorted(v.get("deps", [])) for k, v in nodes.items()}
    edges.update({k: sorted(inputs(v)) for k, v in goals.items()})
    if set(seeds) - edges.keys():
        raise ValueError("未知证明节点")
    missing = sorted({d for deps in edges.values() for d in deps if d not in edges})
    invalid = {k for k, n in nodes.items() if n.get("withdrawn")} | set(missing)
    pending = {k for k, g in goals.items() if not (
        (g["status"] == "verified" and g.get("locator") and g.get("evidence"))
        or (g["status"] == "superseded" and g.get("replacement")))}
    cycle = []
    try:
        order = list(TopologicalSorter(edges).static_order())
    except CycleError as exc:
        order, cycle = [], exc.args[1]
    blocked = set(impact(edges, invalid | pending | set(cycle)))
    assumptions = audit_assumptions(nodes)
    return dict(edges=edges, order=order, cycle=cycle, missing=missing,
                goals=goals, pending=sorted(pending), blocked=sorted(blocked),
                affected=impact(edges, seeds), assumptions=assumptions,
                verified_goals=sorted(k for k, g in goals.items()
                                      if g["status"] == "verified" and k not in blocked))
