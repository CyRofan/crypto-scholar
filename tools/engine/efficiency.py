"""Project accounting from actual dispatches, without estimating missing tokens."""
from datetime import datetime

from crypto_checks.proof_graph import proof_graph
from .state import task_usage

REVIEW = {"proof", "adversary", "cross", "ledger", "lemma", "novelty", "referee",
          "auditor", "visual-reviewer", "failure-reviewer", "outline_review", "policy", "significance"}


def ratio(n, d):
    return n / d if n is not None and d else None


def tokens(task):
    receipt = task.get("receipt", {})
    if type(receipt.get("tokens")) is int:
        return receipt["tokens"]
    if all(type(receipt.get(k)) is int for k in ("input_tokens", "output_tokens")):
        return receipt["input_tokens"] + receipt["output_tokens"]
    return None


def accounting(tasks):
    values = [tokens(t) for t in tasks]
    known = [v for v in values if v is not None]
    return dict(dispatched=len(tasks), receipts=sum(bool(t.get("receipt")) for t in tasks),
                token_reports=len(known), token_coverage=ratio(len(known), len(tasks)),
                reported_tokens=sum(known) if known else None,
                total_tokens=sum(known) if known and len(known) == len(tasks) else None)


def role_costs(rows):
    """Keep cache reads inside input totals. Never treat absent cache data as zero."""
    groups = {}
    for task in rows:
        groups.setdefault(task["request"]["role"], []).append(task)
    result = {}
    for role, tasks in sorted(groups.items()):
        entry = accounting(tasks)
        for field in ("input_tokens", "output_tokens", "cached_tokens"):
            values = [t.get("receipt", {}).get(field) for t in tasks]
            entry[field] = sum(values) if all(type(v) is int and v >= 0 for v in values) else None
        entry["tokens_per_dispatch"] = ratio(entry["total_tokens"], len(tasks))
        entry["input_per_dispatch"] = ratio(entry["input_tokens"], len(tasks))
        result[role] = entry
    return result


def timing(events):
    starts, intervals = {}, []
    for timestamp, key, status in events:
        if status == "dispatched":
            starts[key] = datetime.fromisoformat(timestamp)
        elif key in starts and status not in ("running", "planned"):
            start = starts.pop(key)
            end = datetime.fromisoformat(timestamp)
            if end < start:
                return None
            intervals.append((start, end))
    if not intervals:
        return None
    intervals.sort()
    last = intervals[0][0]
    busy = 0
    for start, end in intervals:
        busy += max(0, (end - max(last, start)).total_seconds())
        last = max(last, end)
    return dict(closed=len(intervals), active=len(starts), busy_seconds=busy,
                span_seconds=(last - intervals[0][0]).total_seconds(),
                longest_task_seconds=max((b-a).total_seconds() for a, b in intervals))


def cost_report(state, events):
    tasks = {k: t for k, t in state.get("tasks", {}).items()
             if t.get("dispatched") or t.get("receipt") or t["status"] in ("running", "dispatched")}
    rows = list(tasks.values())
    usage = list(task_usage({"tasks": tasks}).values())
    total = accounting(rows)
    goals = len(proof_graph(state)["verified_goals"])
    topic = (state["selection"] or {}).get("topic")
    claims = sum(k.startswith("C") and not v.get("withdrawn") and v.get("topic") == topic
                 for k, v in state["nodes"].items())
    files = sum(g["total_input_bytes"] for g in usage)
    repeated = sum(g["repeated_input_bytes"] for g in usage)
    return dict(scope="project_lifetime_per_current_result", **total,
                by_role=role_costs(rows),
                receipt_coverage=ratio(total["receipts"], len(rows)),
                retries=accounting([t for t in rows if t["attempt"] > 1]),
                reviews=accounting([t for t in rows if t["request"]["role"] in REVIEW]),
                file_bytes=files, repeated_bytes=repeated, duplicate_rate=ratio(repeated, files),
                expansion_rate=ratio(sum(bool(t.get("expansions")) for t in rows), len(rows)),
                expanded_bytes=sum(g["expanded_input_bytes"] for g in usage),
                pack_bytes=sum(g["pack_bytes"] for g in usage),
                verified_goals=goals, registered_claims=claims,
                tokens_per_verified_goal=ratio(total["total_tokens"], goals),
                tokens_per_registered_claim=ratio(total["total_tokens"], claims),
                timing=timing(events))
