"""Topic-local failure grouping, retry gates and independent decisions."""
from checks import distinct, fields, require, string, strings
from .state import cross_passed, reviewed, route_verified_locally


def current(s):
    topic = (s["selection"] or {}).get("topic")
    return {k: row for k, row in s.get("failures", {}).items() if row["topic"] == topic}


def paused_routes(s):
    return {route for row in current(s).values() for route, n in row["routes"].items() if n >= 3}


def check_retry(s, event):
    proposed = event["routes"]
    require(isinstance(proposed, dict) and all(isinstance(v, str) for v in proposed.values()), "路线映射无效")
    stems = {claim.split("@")[0] for claim in proposed.values()}
    differences = event.get("differences", {})
    require(isinstance(differences, dict), "differences 须按失败编号列明")
    needed = set()
    for key, row in current(s).items():
        counts = [count for route, count in row["routes"].items()
                  if route in proposed or stems.intersection(row["stems"][route])]
        require(max(counts, default=0) < 3, f"{key} 路线暂停，须先独立复盘")
        if max(counts, default=0) == 2:
            needed.add(key)
            reason = string(differences.get(key), f"differences.{key} 须说明本轮实质区别")
            require(reason.strip() not in row["differences"], "不能重复沿用上轮区别说明")
            row["differences"].append(reason.strip())
    require(set(differences) == needed, "区别说明须与待重试失败编号一致")


def close_failures(s, event, seal):
    rnd = s["active"]
    rows = event.get("failures", [])
    require(isinstance(rows, list), "failures 须为数组")
    require(not rows or "failure_modes" not in event, "两种失败记录不能混用")
    if not rows:
        rows = [dict(category=mode, routes=list(rnd["routes"]), evidence=event["file"],
                     reopen_condition="独立复盘确认新依据") for mode in strings(event.get("failure_modes", []), "failure_modes")]
    require(rows or event["progress"], "无进展须记录失败原因")
    grouped = {}
    for row in rows:
        fields(row, "category routes evidence reopen_condition")
        category = " ".join(string(row["category"], "category").casefold().split())
        routes = strings(row["routes"], "routes", 1)
        require(set(routes) <= rnd["routes"].keys(), "失败路线不属于本轮")
        seal(string(row["evidence"], "evidence"))
        string(row["reopen_condition"], "reopen_condition")
        grouped.setdefault(category, []).append(row)
    rejected = {r for r in rnd["routes"] if not route_verified_locally(rnd["steps"], r)
                or not cross_passed(rnd["steps"], r)}
    missing = rejected - {r for row in rows for r in row["routes"]}
    require(not missing, f"缺失败路线记录 {sorted(missing)}")
    ledger = s.setdefault("failures", {})
    known = {v["category"]: k for k, v in current(s).items()}
    for category, items in grouped.items():
        key = known.get(category, f"F{len(ledger)+1:03d}")
        entry = ledger.setdefault(key, dict(topic=rnd["topic"], category=category, routes={}, stems={},
                                            affected_claims=[], history=[], differences=[], paused=False))
        touched = sorted({r for item in items for r in item["routes"]})
        for route in touched:
            entry["routes"][route] = entry["routes"].get(route, 0) + 1
            claim = rnd["routes"][route]
            entry["stems"].setdefault(route, []).append(claim.split("@")[0])
            entry["affected_claims"].append(claim)
        entry["history"].append(dict(round=rnd["id"], records=items))
        entry["repeat_count"] = len(entry["history"])
        entry["paused"] = max(entry["routes"].values()) >= 3
        if any(entry["routes"][route] == 3 for route in touched):
            entry["needs_review"] = True
    for entry in current(s).values():
        touched = {route for item in grouped.get(entry["category"], []) for route in item["routes"]}
        for route in rnd["routes"].keys() - touched:
            if entry["routes"].get(route, 0) < 3:
                entry["routes"].pop(route, None)
                entry["stems"].pop(route, None)
    return list(grouped)


def reviewers(s, entry):
    excluded = {step["context"] for item in entry["history"]
                for step in s["rounds"][item["round"]]["steps"].values()}
    excluded.update(v["report"]["context"] for v in entry.get("reviews", []))
    return excluded


def review_failure(s, a, seal, *, contract, **kwargs):
    require(contract >= 7 and s["phase"] == "research" and not s["active"], "仅可在轮次之间独立复盘")
    fields(a, "op id decision rationale report", "evidence")
    entry = current(s).get(a["id"])
    require(entry and entry["paused"], "无待复盘失败记录")
    require(a["decision"] in ("resume", "hold"), "复盘结论无效")
    string(a["rationale"], "rationale")
    reviewed(a["report"], seal)
    distinct([a["report"]], reviewers(s, entry))
    if a["decision"] == "resume":
        evidence = string(a.get("evidence"), "evidence")
        require(evidence != a["report"]["file"] and evidence not in {
            row["evidence"] for hit in entry["history"] for row in hit["records"]}, "须提供独立新依据")
        seal(evidence)
        for route, count in list(entry["routes"].items()):
            if count >= 3:
                del entry["routes"][route]
                del entry["stems"][route]
        entry["paused"] = False
    else:
        require("evidence" not in a, "暂停不登记恢复依据")
    entry["needs_review"] = False
    entry.setdefault("reviews", []).append(a)


def failure_pack(s, packet, *, target, **kwargs):
    entry = current(s).get(target)
    require(entry and entry["paused"], "无待复盘失败记录")
    history = entry["history"][-3:]
    packet["context"] = dict(id=target, category=entry["category"], history=history,
                             differences=entry["differences"][-2:])
    packet["allowed_files"] = sorted({row["evidence"] for hit in history for row in hit["records"]})
    packet["excluded_contexts"] = sorted(reviewers(s, entry))
    return packet
