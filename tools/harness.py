"""Local, model-free project journal and evidence checks for AI agent clients."""

from workflow_errors import ERRORS, Parser, WorkflowError, diagnostic, failure
import base64
import hashlib
import json
import sys
import tempfile
from copy import deepcopy
from pathlib import Path

import library
import publication
from diagnostic_cache import DiagnosticCache
from archives import build_archives, library_impact, manifests, package, reproduce, run_experiment, verify_bundle
from checks import (
    advise_venue,
    audit_formal_files,
    audit_manuscript_files,
    bound,
    crypto,
    digest,
    evidence,
    fields,
    lattice,
    novelty,
    numeric,
    rank,
    rank_venues,
    require,
    screen_routes,
)
from engine.packer import deferred_paths
from engine.leases import CLOSED, expired
from engine import (
    CURRENT_CONTRACT,
    REFEREES,
    ROLE_PROMPTS,
    _closure_deps,
    apply,
    build_pack,
    build_plan,
    effective_reviews,
    repair_scope,
    task_usage,
    validate_proposal,
    validate_rerun,
)
from storage import (
    FORMAT,
    JOURNAL,
    VIEW,
    atomic,
    checksum,
    discover_references,
    encode,
    inspect,
    load,
    load_checked,
    locked,
    parse,
    project,
    reference_actions,
    render,
    stamp,
    summary,
)


def make(base, name):
    root = project(base, name)
    root.mkdir(parents=True, exist_ok=False)
    (root / ".lock").write_bytes(b"0")
    for folder in (
        "topics",
        "sources",
        "proofs",
        "dead-ends",
        "novelty",
        "rounds",
        "experiments",
        "venue",
        "paper",
        "reviews",
    ):
        (root / folder).mkdir()
    head = {"format": FORMAT, "name": name, "created": stamp()}
    journal = {"header": head, "events": [], "tip": checksum(head)}
    atomic(root / JOURNAL, encode(journal) + "\n")
    return execute(base, name, "sync", at=0)


def _attach_incremental_revision(root, s, action):
    """Only an explicit revise event can nominate the previous manuscript."""
    require("revision_diff" not in action and "carried_reviews" not in action, "差量和继承记录只能由工具生成")
    prev_id = s.get("revision_base")
    prev_node = s["nodes"].get(prev_id)
    if not prev_node or prev_node.get("withdrawn") or not prev_node.get("preflight"):
        return action

    def assets(pre):
        return (sorted(pre.get("supplementary_evidence", [])),
                sorted((Path(path).name, evidence(root, path)) for path in pre["checked"]
                       if path not in (pre["pdf"], pre["log"]) and not path.endswith(".tex")))

    diff = publication.manuscript_diff(
        root,
        prev_node["source"],
        action["source"],
        evidence_changed=assets(prev_node["preflight"]) != assets(s["preflight"]),
        old_mapping=prev_node.get("preflight", {}).get("mapping"),
        new_mapping=(s.get("preflight") or {}).get("mapping"),
    )
    diff["previous_manuscript"] = prev_id
    updated = dict(action, revision_diff=diff)
    if diff["carry_over_eligible"]:
        prev_eff = effective_reviews(prev_node)
        carried = {}
        for role in diff["carry_over_eligible"]:
            if role in prev_eff and prev_eff[role]["cleared"] is True:
                carried[role] = {
                    "cleared": True,
                    "carried_from": prev_id,
                    "report": prev_eff[role]["report"],
                    "diff_verified": True,
                }
        if carried:
            updated["carried_reviews"] = carried
    return updated


def execute(base, name, command, at=None, actions=None, *, with_plan=False, references=(), approved=(), dry_run=False):
    cursor = {}
    try:
        return _execute(base, name, command, at, actions, with_plan, references, approved, dry_run, cursor)
    except ERRORS as exc:
        if command != "apply":
            raise
        problem = diagnostic(exc, cursor.get("op", command))
        if cursor:
            problem.event, problem.op = cursor["index"], cursor["op"]
        problem.preview = dry_run
        if problem is exc:
            raise
        raise problem from exc


def _execute(base, name, command, at, actions, with_plan, references, approved, dry_run, cursor):
    require(not dry_run or command == "apply", "仅 apply 支持预演")
    deferred, virtual = [], {}
    root = project(base, name)
    expand = command == "pack-expand"
    if expand:
        require(actions and len(actions) == 1 and actions[0].get("op") == "pack_expand", "缺补件请求")
        command = "apply"
    writing = command in ("apply", "sync")
    with locked(root, writing and not dry_run):
        j, s, files = load(root)
        view = root / VIEW
        require(not view.is_symlink(), "STATE.md 不可为符号链接")
        issues = inspect(root, files)
        matches = view.is_file() and view.read_text(encoding="utf-8") == render(j, s)
        skipped = []
        if writing:
            require(at == len(j["events"]), "检查点已变化，先重新读取 status",
                    "E_STATE_REVISION", field="at", expected=len(j["events"]), received=at)
            require(not issues, "证据异常，先恢复原文件 " + "、".join(issues), "E_EVIDENCE_INTEGRITY", recoverable=False)
            if command == "apply":
                require(matches, "STATE.md 缺失或与日志不一致，请先核对后 sync")
                require(isinstance(actions, list) and actions, "需要非空事件或事件数组")
                if references:
                    require(len(actions) == 1, "--reference 只适用于单个 scope 事件")
                    cursor.update(index=1, op="scope")
                    actions, skipped = reference_actions(root, s, files, actions[0], references,
                                                         virtual if dry_run else None)
                commits = [
                    a
                    for a in actions
                    if isinstance(a, dict) and a.get("op") == "task" and a.get("status") == "committed"
                ]
                if commits:
                    cursor.update(index=actions.index(commits[0])+1, op="task")
                    require(len(commits) == 1 and actions[0] == commits[0], "提交回执须位于批次首位")
                    current = s.get("tasks", {}).get(commits[0].get("task_id"))
                    require(current and current["status"] in ("validated", "committed"), "缺已验证回执")
                    proposed = current["receipt"]["proposed_events"]
                    require(encode(actions[1:]) == encode(proposed), "须显式核准并逐项提交已验证的提议")
                    if current["status"] == "committed":
                        actions = actions[:1]
                for index, action in enumerate(actions, 1):
                    cursor.update(index=1 if references else index,
                                  op=action.get("op") if isinstance(action, dict) else None)
                    names = set()
                    now = stamp()
                    require(isinstance(action, dict), "需要事件对象")
                    op = action.get("op")
                    require(isinstance(op, str) and op, "缺操作名", "E_INPUT_OPERATION", field="op")
                    if op == "venue_lock" and action["policy"]["kind"] == "target_draft":
                        action = deepcopy(action)
                        action["policy"]["rules"]["ranking_version"] = 2
                    if op == "failure_review":
                        report_sha = evidence(root, action["report"]["file"])
                        require(report_sha not in files.values(), "复盘须使用独立报告")
                        if action.get("decision") == "resume":
                            basis = evidence(root, action["evidence"])
                            require(basis != report_sha and basis not in files.values(), "恢复依据须为新证据")
                    if op == "source_review":
                        sha = evidence(root, action["report"]["file"])
                        require(sha not in files.values(), "补读报告不得复用冻结证据内容")
                    if op == "task_renew":
                        task = s.get("tasks", {}).get(action["task_id"])
                        require(task, "任务不存在", "E_STATE_TASK_UNKNOWN", field="task_id")
                        current_packet(root, s, files, task)
                    if op == "pack_expand":
                        require(expand and len(actions) == 1, "补件仅可通过 pack-expand")
                        task = s.get("tasks", {}).get(action["task_id"])
                        require(task and task["status"] in ("dispatched", "running"), "任务未派发或已关闭")
                        packet = task_packet(root, s, files, **task["request"])
                        require(packet["input_digest"] == task["input_digest"]
                                and task["context"] not in packet["excluded_contexts"], "任务已过期或上下文冲突")
                        path = action["path"]
                        sha = task.get("deferred", {}).get(path)
                        require(sha and path in packet["available_on_request"] and files.get(path) == sha,
                                "补件未获角色授权或版本已失效")
                        data = (root / path).read_bytes()
                        require(hashlib.sha256(data).hexdigest() == sha, "补件内容已变化")
                        action = dict(action, input_digest=task["input_digest"], sha256=sha, size=len(data))
                    if op == "rerun":
                        fields(action, "op id")
                        require(len(actions) == 1, "复跑须单独提交以保存失败版本")
                        key = action["id"]
                        exp = validate_rerun(s, key)
                        sha = files[exp["script"]]
                        if dry_run:
                            deferred.append(dict(op="rerun", id=key, sha256=sha, approved=sha in approved))
                            continue
                        require(sha in approved, "请独立授权此脚本摘要", "E_EVIDENCE_APPROVAL")
                        result = run_experiment(root, files, key, exp, sha)
                        action = dict(action, result=result, script_digest=sha)
                    elif op == "task":
                        previous = s.get("tasks", {}).get(action["task_id"])
                        if previous and previous["status"] == action["status"]:
                            last = next(
                                r["action"]
                                for r in reversed(j["events"])
                                if r["action"]["op"] == "task" and r["action"].get("task_id") == action["task_id"]
                            )
                            if action["status"] == "planned" and "resources" in last:
                                action = dict(action, **{k:last[k] for k in ("resources","deferred","pack_bytes","resource_hashes") if k in last})
                            require(last == action, "重复回执内容冲突")
                            continue
                        if action["status"] not in CLOSED:
                            if previous and action["status"] == "planned":
                                raise WorkflowError("重试须用新任务编号", "E_STATE_TASK_REUSED", field="task_id")
                            task = previous or action
                            packet = task_packet(root, s, files, **task["request"])
                            if action["status"] == "planned":
                                require(action["attempt"] == packet["attempt"], "尝试号不连续")
                                action = dict(
                                    action,
                                    deferred={p:files[p] for p in packet["available_on_request"]},
                                    pack_bytes=len(encode(packet).encode("utf8")),
                                    resource_hashes=list(packet["inputs"].values()),
                                    resources={
                                        sha: (root / path).stat().st_size
                                        for path, sha in packet["inputs"].items()
                                    },
                                )
                            if action["status"] == "returned":
                                receipt = action["receipt"]
                                for field, value in (
                                    ("task_id", action["task_id"]),
                                    ("target", task["request"].get("target")),
                                    ("input_digest", action["input_digest"]),
                                ):
                                    require(receipt.get(field, value) == value, "回执身份冲突")
                                for proposed in receipt["proposed_events"]:
                                    validate_proposal(packet, proposed)
                                    if proposed.get("op") == "finish" and "deferred" in task:
                                        available = set(packet["inputs"]) | {x["path"] for x in task.get("expansions", [])}
                                        reports = packet["context"]["reviews_submitted"].values()
                                        require(all(r["file"] in available for r in reports),
                                                "终审回执须先取得相关独立审稿报告")
                                    if proposed.get("op") in ("review", "outline_review", "significance", "finish"):
                                        require(
                                            proposed["report"]["context"] == task["context"]
                                            and proposed["report"]["file"] in receipt["evidence_files"],
                                            "提议的复核证据与回执不符",
                                        )
                                paths = action["receipt"]["evidence_files"]
                                require(not set(paths).intersection(set(packet["inputs"]) | set(packet["available_on_request"])), "回执不能复用输入")
                            require(
                                packet["input_digest"] == action["input_digest"]
                                and task["context"] not in packet["excluded_contexts"],
                                "过期任务或上下文污染",
                            )
                    if op in ("preflight", "manuscript", "finish"):
                        item = (
                            action
                            if op == "preflight"
                            else (
                                s.get("preflight")
                                if op == "manuscript"
                                else s["nodes"].get(action.get("id"), {}).get("preflight")
                            )
                        )
                        require(item and s.get("venue") and s["writing"], "缺少有效预检输入")
                        if op == "preflight":
                            require("diagnostics" not in item, "预检诊断由工具生成")
                        result = publication.preflight(root, s, item, strict=True)
                        require(result["ok"], "、".join(result["issues"]), "E_MANUSCRIPT_PREFLIGHT")
                        if op in ("preflight", "manuscript"):
                            mapped = parse((root / item["mapping"]).read_text(encoding="utf8"))
                            supplied = action.get("supplementary_evidence", item.get("supplementary_evidence", []))
                            require(isinstance(supplied, list), "supplementary_evidence 须为列表")
                            extra = set(supplied)
                            extra.update(row["node"] for row in mapped if row["node"].startswith("X"))
                            if extra:
                                action = dict(action, supplementary_evidence=sorted(extra))
                        if op == "preflight":
                            from crypto_checks.visual_pages import report_pages
                            report = item["visual"]["file"]
                            report_hash = evidence(root, report)
                            checked_pages = report_pages((root / report).read_text(encoding="utf-8-sig"),
                                                         result["pdf_sha256"], result["visual_priority_pages"],
                                                         result["summary"]["pages"])
                            result["summary"].update(pdf_sha256=result["pdf_sha256"], checked_pages=checked_pages,
                                                     visual_report=report, visual_pdf=item["pdf"],
                                                     visual_reasons=result["visual_reasons"],
                                                     visual_priority_pages=result["visual_priority_pages"],
                                                     coverage=result["coverage"],
                                                     visual_coverage=("full" if len(checked_pages) == result["summary"]["pages"]
                                                                      else "risk-based"))
                            action = dict(action, checked=result["checked_files"], diagnostics=result["summary"])
                        else:
                            require(result["checked_files"] == item["checked"], "预检依赖变化")
                    if op == "manuscript":
                        action = _attach_incremental_revision(root, s, action)
                    if op in ("review", "finish"):
                        report_hash = evidence(root, action["report"]["file"])
                        if op == "review":
                            current = s["nodes"].get(action.get("id"), {}).get("preflight", {})
                            inputs = current.get("checked", []) + [current.get("edits"), current.get("mapping")]
                            require(
                                report_hash not in {files[p] for p in inputs if p in files},
                                "审稿报告与预检输入重复",
                            )
                        prior = [
                            r["report"]["file"]
                            for n in s["nodes"].values()
                            for r in n.get("reviews", {}).values()
                        ]
                        prior.extend(n["audit"]["report"]["file"] for n in s["nodes"].values() if n.get("audit"))
                        require(all(report_hash != files[f] for f in prior), "报告内容重复，请独立复核")
                    if op == "finish":
                        require(
                            action.get("id") == s["manuscript"]
                            and all(
                                k in action
                                for k in ("summary", "disclosure", "policy_review", "responses", "assessment")
                            ),
                            "缺少终审材料",
                        )
                        extra = {
                            action[k]: evidence(root, action[k])
                            for k in ("summary", "disclosure", "policy_review", "responses")
                        }
                        require("archive_check" not in action, "归档回执只能由工具生成")
                        if s["venue"]["policy"]["kind"] not in ("internal", "target_draft"):
                            ai = action.get("ai_record", {})
                            locator = ai.get("locator")
                            require(
                                isinstance(locator, str)
                                and locator.strip()
                                and locator in (root / action["disclosure"]).read_text(),
                                "AI 披露位置不存在",
                            )
                        action = dict(action, packages=manifests(s, action, {**files, **extra}))
                        experiments = {
                            k: s["nodes"][k]["experiment"]
                            for k in _closure_deps(s, [action["id"]])
                            if k.startswith("X")
                        }
                        if dry_run:
                            deferred.append(dict(op="finish", checks=["build_archives", "unzip", "rerun"],
                                                 scripts={k:files[x["script"]] for k,x in experiments.items()}))
                        require(
                            dry_run or all(files[e["script"]] in approved for e in experiments.values()),
                            "终审解压复跑需逐项授权脚本摘要",
                        )
                        if not dry_run:
                            candidate = deepcopy(s)
                            apply(candidate, deepcopy(action), lambda _: None, now=now, checking_archives=True)
                            with tempfile.TemporaryDirectory() as tmp:
                                receipt = build_archives(root, candidate, {**files, **extra}, experiments, Path(tmp))
                                require(receipt["ok"], "解压复跑失败，拒绝终审", "E_ARCHIVE_RERUN")
                                action = dict(action, archive_check=receipt)
                    apply(s, deepcopy(action), names.add, now=now, contract=CURRENT_CONTRACT,
                          checking_archives=dry_run and op == "finish")
                    if op == "register" and "measurement" in action.get("experiment", {}):
                        from crypto_checks.experiment_audit import audit_experiment
                        audit_experiment(root, action["experiment"])
                    sealed = {k: virtual[k] if k in virtual else evidence(root, k) for k in sorted(names)}
                    if op == "preflight":
                        require(sealed[action["visual"]["file"]] == report_hash, "登记期间视觉报告变化")
                        require(sealed[action["pdf"]] == action["diagnostics"]["pdf_sha256"], "视觉检查后 PDF 变化")
                    for k, value in sealed.items():
                        require(files.setdefault(k, value) == value, f"已冻结文件变化 {k}")
                    record = {
                        "rev": len(j["events"]) + 1,
                        "time": now,
                        "contract": CURRENT_CONTRACT,
                        "action": action,
                        "files": sealed,
                        "prev": j["tip"],
                    }
                    j["tip"] = checksum(record)
                    j["events"].append(record)
                cursor.clear()
                require(not inspect(root, {k:v for k,v in files.items() if k not in virtual}), "写入期间证据发生变化",
                        "E_EVIDENCE_INTEGRITY", recoverable=False)
                if dry_run:
                    result = dict(ok=True, dry_run=True, persisted=False, rev=at,
                                  validated_events=len(j["events"])-at, deferred=deferred,
                                  complete=not deferred, projected_phase=s["phase"] if not deferred else None)
                    if with_plan and not deferred:
                        result["plan"] = build_plan(s, stamp())
                    return result
                if with_plan:
                    dispatch = recovery_plan(root, s, files)
                atomic(root / JOURNAL, encode(j) + "\n")
            if command == "sync" and view.exists() and not matches:
                with tempfile.NamedTemporaryFile(
                    dir=root, prefix="STATE-backup-", suffix=".md", delete=False
                ) as backup:
                    backup.write(view.read_bytes())
            atomic(view, render(j, s))
            j, s, files = load(root)
            require(view.read_text(encoding="utf-8") == render(j, s), "检查点复读失败")
            matches = True
        if not matches:
            issues.append("STATE.md 缺失或与日志不一致，核对日志后使用 sync")
        if expand:
            require(not issues and matches, "检查点不一致，拒绝交付补件")
            try:
                content = data.decode("utf8")
                encoding = "utf-8"
            except UnicodeDecodeError:
                content = base64.b64encode(data).decode("ascii")
                encoding = "base64"
            return dict(ok=True, rev=len(j["events"]), task_id=action["task_id"], path=path, sha256=sha,
                        size=len(data), encoding=encoding, content=content)
        result = summary(j, s)
        if command == "verify":
            from crypto_checks.assumption_registry import audit_assumptions
            registry = audit_assumptions(s["nodes"])
            result["assumption_audit"] = {k: registry[k] for k in ("ok", "issues", "warnings")}
            from engine.sources import obligations
            result["resolved_sources"] = [row["source"] for row in obligations(s) if row["stage"] == "impact_resolved"]
            result["reading_queue"] = library.reading_queue(s)
        result.update(ok=not issues, issues=issues, evidence=len(files))
        if command == "apply" and actions and actions[-1].get("op") == "rerun":
            result["rerun"] = s["reruns"][actions[-1]["id"]]
        if s["final"] and "assessment" in s["final"]:
            policy = s["venue"]["policy"]
            delivery = dict(reading_queue=library.reading_queue(s), target=policy["identity"], template=policy["class"],
                            anonymous=policy["anonymous"], limit=policy["pages"],
                            pages=s["nodes"][s["manuscript"]]["preflight"].get("diagnostics", {}).get("pages"),
                            pending=policy["rules"].get("pending", []))
            if policy["kind"] == "target_draft":
                advice = advise_venue(policy["rules"]["evidence"], policy["rules"].get("ranking_version", 1))
                matched = advice.get("ranked", {}).get(policy["identity"])
                if matched:
                    delivery.update(match=matched, roles=advice["roles"], score_scope=advice["scope"])
                delivery.update(grade=advice["grade"], basis=advice["basis"], gaps=(matched or advice)["gaps"],
                                alternatives=[k for k in advice["candidates"] if k != policy["identity"]])
            result.update(
                delivery=delivery,
                reruns=s["final"].get("archive_check", {}).get("reruns", []),
                assessment=s["final"]["assessment"],
                eligibility=s["final"]["eligibility"],
                human_review="pending",
            )
        legacy = [
            t["id"]
            for t in s["topics"]
            if t["novelty"] == "clear" and not (t.get("paths") and t.get("scope"))
        ]
        legacy.extend(
            k
            for k, node in s["nodes"].items()
            if k.startswith("C") and not node.get("withdrawn") and not novelty(node["novelty"])["eligible"]
        )
        if legacy:
            result["legacy_coverage"] = sorted(legacy)
            result["next"] = "旧查新记录缺结构化路径，重用前请补查并升版"
        if issues:
            result.update(phase="暂停使用，需核查", next="修复一致性问题，禁止放行")
        if command == "apply":
            warnings = [dict(id=x["id"], code="missing_experiment", message="缺复跑入口")
                        for x in actions if x["op"] == "register" and x["id"].startswith("X") and "experiment" not in x]
            if warnings:
                result["warnings"] = warnings
                if with_plan and not issues and not legacy:
                    dispatch["warnings"] = warnings
        if command == "apply" and references:
            result.update(references=s["scope"]["references"], skipped=skipped)
        if command == "apply" and with_plan and not issues and not legacy:
            if "reruns" in result:
                dispatch.update(reruns=result["reruns"], delivery=result["delivery"], eligibility=result["eligibility"])
            if "rerun" in result:
                dispatch["rerun"] = result["rerun"]
            if references:
                dispatch.update(references=s["scope"]["references"], skipped=skipped)
            dispatch.update(ok=True, rev=result["rev"], evidence=len(files))
            return dispatch
        if command == "status":
            result["state"] = s
        if command == "metrics":
            result["state"] = s
            result["task_events"] = [(r["time"], r["action"]["task_id"], r["action"]["status"])
                                     for r in j["events"] if r["action"]["op"] == "task"]
            result["counts"] = dict(
                reopen_count=sum(r["action"]["op"] == "reopen" for r in j["events"]),
                rerun_count=sum(r["action"]["op"] == "rerun" for r in j["events"]),
                archive_rerun_count=sum(len(r["action"].get("archive_check", {}).get("reruns", []))
                                        for r in j["events"] if r["action"]["op"] == "finish"))
        return result


def current_packet(root, state, files, task):
    packet = task_packet(root, state, files, **task["request"])
    require(packet["input_digest"] == task["input_digest"]
            and task["context"] not in packet["excluded_contexts"], "输入或隔离上下文变化")
    return packet


def recovery_plan(root, state, files):
    out = build_plan(state, stamp())
    for key, resume in out.get("resume", {}).items():
        current = state["tasks"][key]
        try:
            current_packet(root, state, files, current)
        except (ValueError, KeyError, OSError) as exc:
            resume.update(next_status="invalid", reason=str(exc))
        if resume["next_status"] == "committed":
            resume["proposed_events"] = current["receipt"]["proposed_events"]
    return out


def task_report(base, name, command, at=None):
    root = project(base, name)
    with locked(root, False):
        journal, state, files, issues, _ = load_checked(root)
        require(not issues, "、".join(issues))
        rev = len(journal["events"])
        require(at is None or rev == at, "检查点已变化，先重新读取 status", "E_STATE_REVISION", field="at", expected=rev, received=at)
        tasks = state.get("tasks", {})
        now = stamp()
        rows, close, retry = [], [], []
        latest = {checksum(t["request"]): k for k,t in tasks.items()}
        for key, task in tasks.items():
            status = task["status"]
            row = dict(task_id=key, request=task["request"], status=status, attempt=task["attempt"],
                       lease_until=task.get("lease_until"), has_receipt="receipt" in task)
            rows.append(row)
            if status == "committed" or status in ("cancelled", "superseded") or state["phase"] == "ended":
                continue
            if status in CLOSED and latest[checksum(task["request"])] != key:
                continue
            try:
                packet = task_packet(root, state, files, **task["request"])
                stale = packet["input_digest"] != task["input_digest"] or task["context"] in packet["excluded_contexts"]
            except (OSError, ValueError, KeyError, TypeError) as exc:
                row["problem"] = str(exc)
                packet, stale = None, True
            if status not in CLOSED and (stale or expired(task, now)):
                target = "invalid" if stale else "expired"
                row["next_status"] = target
                close.append(dict(op="task", task_id=key, input_digest=task["input_digest"], status=target,
                                  reason="输入或隔离上下文变化" if stale else "租约已到期"))
            elif status not in CLOSED:
                row["next_status"] = {"planned":"dispatched","dispatched":"running","running":"returned",
                                      "returned":"validated","validated":"committed"}[status]
                continue
            occupied = packet and any(k != key and t["input_digest"] == packet["input_digest"]
                                      and t["status"] not in CLOSED for k, t in tasks.items())
            if (packet and not occupied and latest[checksum(task["request"])] == key
                and task.get("topic") == (state.get("selection") or {}).get("topic")
                and (not task.get("round_id") or task["round_id"] == (state.get("active") or {}).get("id"))):
                retry.append(dict(previous=key, request=task["request"], attempt=packet["attempt"],
                                  input_digest=packet["input_digest"], task_id=packet["suggested_task_id"]))
    result = dict(ok=True, rev=rev, tasks=rows)
    if command != "tasks":
        result.update(close=close, retry=retry, persisted=False)
    if command == "recover" and at is not None and close:
        outcome = execute(base, name, "apply", at=at, actions=close)
        result = task_report(base, name, "retry-plan", outcome["rev"])
        result.update(persisted=True, closed=close)
    return result


def plan(base, name):
    root = project(base, name)
    with locked(root, False):
        j, s, files, issues, _ = load_checked(root)
        if issues:
            return {"ok": False, "project": s["project"], "rev": len(j["events"]), "issues": issues}
        out = recovery_plan(root, s, files)
        out.update(ok=True, rev=len(j["events"]))
        return out


def pack(
    base,
    name,
    role,
    *,
    round_id=None,
    route=None,
    target=None,
    referee_role=None,
    premises=(),
    output=None,
    all_roles=False,
):
    root = project(base, name)
    with locked(root, False):
        j, s, files, issues, _ = load_checked(root)
        if issues:
            return {"ok": False, "project": s["project"], "rev": len(j["events"]), "issues": issues}
        if all_roles:
            memo = {}
            require(role == "referee" and not (referee_role or output or premises or route or round_id),
                    "--all-roles 仅用于独立 referee 批量返回")
            node = s["nodes"].get(target or s["manuscript"])
            require(node and "reviews" in node, "缺稿件")
            rev = len(j["events"])
            packets = {r: dict(task_packet(root, s, files, memo=memo, role=role, target=target, referee_role=r),
                               ok=True, rev=rev) for r in REFEREES if r not in effective_reviews(node)}
            return dict(ok=True, rev=rev, packets=packets)
        packet = task_packet(
            root,
            s,
            files,
            role=role,
            round_id=round_id,
            route=route,
            target=target,
            referee_role=referee_role,
            premises=premises,
        )
        packet.update(ok=True, rev=len(j["events"]))
        if output:
            require(not output.resolve().is_relative_to(root.resolve()), "隔离副本须在项目外")
            output.mkdir(mode=0o700, parents=True, exist_ok=False)
            for path, sha in packet["inputs"].items():
                data = (root / path).read_bytes()
                require(hashlib.sha256(data).hexdigest() == sha, "复制期间文件变化")
                dest = output / path
                dest.parent.mkdir(parents=True, exist_ok=True)
                with dest.open("xb") as stream:
                    stream.write(data)
                dest.chmod(0o400)
            packet["output"] = str(output)
        return packet


def compact_packet(packet):
    """Drop redundant lists only after validating the full authorization and digest."""
    if not packet.get("ok"):
        return packet
    context = dict(packet["context"])
    result = dict(packet, context=context)
    if result["allowed_files"] == list(result["inputs"]):
        del result["allowed_files"]
    if "available_nodes" in context and "ledger_cards" in context:
        ids = [c["id"] for c in context["ledger_cards"] if c["id"][0] in "SLX"]
        if ids == context["available_nodes"]:
            del context["available_nodes"]
    return result


def task_packet(root, s, files, *, memo=None, **request):
    # A single locked all-roles read may share digest work, never role decisions.
    memo = {} if memo is None else memo

    def file_digest(path, frozen=False):
        key = (path, frozen)
        if key not in memo:
            memo[key] = evidence(root, path) if frozen else digest(path)
        return memo[key]

    premises = request.pop("premises", ())
    role = request["role"]
    packet = build_pack(s, **request)
    if role == "visual-reviewer":
        packet["context"]["pdf_sha256"] = evidence(root, request["target"])
    if role == "auditor":
        packet["context"]["verified_inputs"] = len(packet["allowed_files"])
    if role == "referee" and request.get("referee_role") == "correctness":
        mid = packet["context"]["manuscript"]
        mapping = s["nodes"][mid].get("preflight", {}).get("mapping")
        if mapping and mapping not in packet["allowed_files"]:
            packet["allowed_files"].append(mapping)
    if premises:
        require(role == "lemma", "--premise 只用于独立引理复验")
        for key in premises:
            node = s["nodes"].get(key)
            require(
                node
                and not node.get("withdrawn")
                and key[0] in "SL"
                and node.get("kind", "public") == "public",
                f"禁用或未登记前提 {key}",
            )
            if node["file"] not in packet["allowed_files"]:
                packet["allowed_files"].append(node["file"])
            if key not in packet["context"]["allowed_deps"]:
                packet["context"]["allowed_deps"].append(key)
        packet["context"]["allowed_deps"].sort()

    hashes = {}
    for path in packet["allowed_files"]:
        sha = file_digest(path, frozen=True)
        if path in files:
            require(files[path] == sha, f"冻结输入已变化 {path}")
        hashes[path] = sha

    # Prevent forbidden reviews/notes/sibling drafts from leaking into isolated packets.
    if role in ("failure-reviewer", "visual-reviewer", "reproducer", "scout", "significance", "proof", "adversary", "cross", "novelty", "referee", "lemma", "outline_review"):
        forbidden = {r["report"]["file"] for r in s.get("source_review_history", [])}
        forbidden.update(r["report"]["file"] for entry in s.get("failures", {}).values()
                         for r in entry.get("reviews", []))
        if s.get("venue") and role != "referee":
            forbidden.add(s["venue"]["report"]["file"])
        if s.get("approval"):
            forbidden.add(s["approval"]["report"]["file"])
        forbidden.update(v["report"]["file"] for v in s.get("significance", {}).values())
        forbidden.update(t["audit"]["file"] for t in s["catalog"].values() if "audit" in t)
        for n in s["nodes"].values():
            if n.get("preflight"):
                if n["preflight"].get("edits"):
                    forbidden.add(n["preflight"]["edits"])
                forbidden.add(n["preflight"]["visual"]["file"])
            forbidden.update(r["report"]["file"] for r in n.get("reviews", {}).values())
            for field in ("verification", "audit", "novelty"):
                if field in n:
                    item = n[field]
                    forbidden.add(item.get("report", item)["file"])
            if role == "lemma" and n.get("reproduction"):
                forbidden.add(n["reproduction"]["file"])
            if role == "lemma" and "source" in n:
                forbidden.update([n["source"], n["pdf"]])
        proofs = set()
        if role == "referee" and request.get("referee_role") == "correctness":
            for dep in packet["context"]["active_deps"]:
                claim = s["nodes"][dep]
                if dep.startswith("C"):
                    proofs.add((claim.get("round"), claim.get("route", "") + ".proof"))
        for rid, rnd in list(s["rounds"].items()) + [(None, s["active"])]:
            for label, step_item in (rnd or {}).get("steps", {}).items():
                if (rid, label) in proofs:
                    continue
                if role == "lemma" or not label.endswith(".draft"):
                    forbidden.add(step_item["file"])
        if role in ("proof", "adversary", "novelty", "significance"):
            needed = packet["context"].get("target")
            permitted = {needed.get("file")} if isinstance(needed, dict) else set()
            if role in ("proof", "adversary"):
                rnd = s["active"] if not request.get("round_id") else s["rounds"].get(request["round_id"], s["active"])
                if rnd:
                    permitted.add(rnd["steps"].get(str(request.get("route")) + ".draft", {}).get("file"))
            if role == "significance" and needed in s["nodes"]:
                permitted.add(s["nodes"][needed]["file"])
            for rnd in list(s["rounds"].values()) + [s["active"]]:
                forbidden.update(
                    step_item["file"]
                    for label, step_item in (rnd or {}).get("steps", {}).items()
                    if label.endswith(".draft") and step_item["file"] not in permitted
                )
        blocked = {files[p] for p in forbidden if p in files}
        blocked.update(file_digest(root / fname) for fname in (VIEW, JOURNAL))
        require(not blocked.intersection(hashes.values()), "必要输入与禁用内容冲突")

    repository = Path(__file__).resolve().parents[1]
    packet["guidance"] = {
        path: file_digest(repository / path) for path in [packet["prompt"], *packet["domain_guides"]]
    }
    body = {k: v for k, v in packet.items() if k != "excluded_contexts"}
    fingerprint = checksum(
        [
            body,
            hashes,
            (s["selection"] or {}).get("topic"),
            s["total"],
            s.get("venue", {}).get("version"),
            s.get("outline", {}).get("version"),
        ]
    )
    # Keep the complete authorized input set in the fingerprint, including L2.
    deferred = [path for path in deferred_paths(packet) if path in files]
    for path in deferred:
        hashes.pop(path)
    packet["available_on_request"] = deferred
    packet["allowed_files"] = list(hashes)
    attempts = [v["attempt"] for v in s.get("tasks", {}).values() if v["input_digest"] == fingerprint]
    attempt = max(attempts, default=0) + 1
    packet.update(
        input_digest=fingerprint,
        inputs=hashes,
        isolation="allowlist-only",
        suggested_task_id=checksum([s["project"], fingerprint, attempt]),
        attempt=attempt,
    )
    return packet


def audit_manuscript(
    base,
    name,
    *,
    manuscript_id=None,
    bib_paths=(),
    log_path=None,
    claims_map_path=None,
    use_cache=True,
    forbidden_terms=(),
):
    root = project(base, name)
    with locked(root, False):
        j, s, _, issues, _ = load_checked(root)
        if issues:
            return {"ok": False, "project": s["project"], "rev": len(j["events"]), "issues": issues}
        mid = manuscript_id or s["manuscript"]
        require(mid and mid in s["nodes"] and mid.startswith("M"), "缺少有效稿件版本")
        node = s["nodes"][mid]
        require(not node.get("withdrawn"), f"稿件已撤回 {mid}")
        resolved_log = log_path
        if resolved_log is None:
            cand_log = Path(node["source"]).with_suffix(".log").as_posix()
            if (root / cand_log).is_file():
                resolved_log = cand_log
        cmap = None
        claims_map_path = claims_map_path or node.get("preflight", {}).get("mapping")
        if claims_map_path is not None:
            evidence(root, claims_map_path)
            cmap = parse((root / claims_map_path).read_text(encoding="utf-8"))
        cache = DiagnosticCache(root, "audit-manuscript", s.get("venue"), use_cache)
        res = audit_manuscript_files(
            root,
            node["source"],
            pdf_path=node["pdf"],
            cache=cache,
            bib_paths=bib_paths,
            log_path=resolved_log,
            claims_map=cmap,
            nodes=s["nodes"],
            anonymous=s.get("venues", {})
            .get(node.get("venue"), {})
            .get("policy", {})
            .get("anonymous", True),
            public_links=node.get("preflight", {}).get("public_links", {}),
            required_claims=[k for k in node.get("deps", []) if k.startswith("C")],
            forbidden_terms=forbidden_terms,
        )
        if node.get("preflight", {}).get("diagnostics", {}).get("claim_trace_version") == 1:
            trace = publication.trace_claims(root, s, dict(source=node["source"], mapping=claims_map_path),
                                             [k for k in node["deps"] if k.startswith("C")])
            res["issues"].extend(trace["issues"])
            res["warnings"].extend(trace["warnings"])
        for dep in node.get("deps", []):
            if s["nodes"].get(dep, {}).get("withdrawn"):
                res["issues"].append(f"稿件依赖的主张已撤回: {dep}")
        res["ok"] = not res["issues"]
        res.update(cache=cache.stats(), project=s["project"], rev=len(j["events"]), manuscript=mid)
        return res


def _build_parser(validators):
    parser = Parser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("runs"), help="研究项目父目录")
    sub = parser.add_subparsers(dest="cmd", required=True)
    no_name_cmds = {
        "venue-list", "venue-show",
        "list",
        "formal",
        "references",
        "doctor",
        "library-show",
        "library-cache",
        "verify-bundle",
        *validators,
    }
    all_cmds = (
        "venue-list", "venue-show", "venue-check", "template-check",
        "verify-bundle",
        "metrics", "cost-report", "proof-graph", "tasks", "recover", "retry-plan",
        "library-show",
        "library-cache",
        "library-impact",
        "library-attach",
        "repair-scope",
        "package",
        "doctor",
        "generate-tables",
        "audit-experiments",
        "audit-assumptions",
        "audit-claims",
        "audit-structure",
        "preflight-manuscript",
        "reproduce",
        "init",
        "references",
        "status",
        "verify",
        "plan",
        "pack",
        "pack-expand",
        "formal",
        "audit-manuscript",
        "apply",
        "sync",
        "list",
        *validators,
    )
    for cmd in all_cmds:
        p = sub.add_parser(cmd)
        if cmd not in no_name_cmds:
            p.add_argument("name")
        if cmd in ("preflight-manuscript", "audit-manuscript", "audit-experiments", "template-check"):
            p.add_argument("--no-cache", action="store_true")
        if cmd == "generate-tables":
            p.add_argument("--mapping", required=True)
            p.add_argument("--source")
            p.add_argument("--check", action="store_true")
        if cmd == "recover":
            p.add_argument("--at", type=int)
        if cmd == "venue-show":
            p.add_argument("--venue", required=True)
            p.add_argument("--edition")
        if cmd == "template-check":
            p.add_argument("--source")
        if cmd == "library-attach":
            p.add_argument("--source", required=True)
            p.add_argument("--pdf", type=Path, required=True)
        if cmd == "proof-graph":
            p.add_argument("--id", action="append", default=[])
        if cmd == "plan":
            p.add_argument("--compact", action="store_true")
        if cmd == "repair-scope":
            p.add_argument("--id", action="append", required=True)
        elif cmd == "library-impact":
            p.add_argument("--also", action="append", default=[])
        if cmd in ("library-show", "library-cache", "library-impact"):
            p.add_argument("--alias", required=True)
            if cmd != "library-show":
                p.add_argument("--version", required=True)
            if cmd == "library-cache":
                p.add_argument("--source", type=Path, required=True)
                p.add_argument("--licensed", action="store_true")
        elif cmd == "verify-bundle":
            p.add_argument("--folder", type=Path, required=True)
            p.add_argument("--internal", required=True)
            p.add_argument("--anonymous", required=True)
            p.add_argument("--approve-sha256", action="append", default=[])
        elif cmd == "doctor":
            p.add_argument("--formal", action="append", choices=["lean", "easycrypt", "tamarin-prover"], default=[])
            p.add_argument("--cache", type=Path)
            p.add_argument("--require-references", action="store_true")
        elif cmd == "package":
            p.add_argument("--output", type=Path, required=True)
            p.add_argument("--approve-sha256", action="append", default=[])
        elif cmd in ("audit-structure", "preflight-manuscript"):
            p.add_argument("--source", required=True)
            if cmd == "preflight-manuscript":
                p.add_argument("--visual-limit", type=int, default=6)
                for option in ("pdf", "log", "mapping"):
                    p.add_argument("--" + option, required=True)
                p.add_argument("--forbidden-term", action="append", default=[])
        elif cmd == "reproduce":
            p.add_argument("--restrict-project", action="store_true")
            p.add_argument("--id", required=True)
            p.add_argument("--approve-sha256", required=True)
        elif cmd == "init":
            p.add_argument("--no-default-references", action="store_true", help="不检查当前目录下的 references/")
        elif cmd == "pack-expand":
            p.add_argument("--task", required=True)
            p.add_argument("--output", type=Path, help="将补件写入项目外已有隔离目录")
            p.add_argument("--input", required=True)
            p.add_argument("--reason", required=True)
            p.add_argument("--at", type=int)
        elif cmd == "pack":
            p.add_argument("--premise", action="append", default=[])
            p.add_argument("--output", type=Path)
            p.add_argument("--role", required=True, choices=sorted(ROLE_PROMPTS))
            p.add_argument("--round", dest="round_id")
            p.add_argument("--route")
            p.add_argument("--target")
            p.add_argument("--referee-role")
            p.add_argument("--all-roles", action="store_true")
            p.add_argument("--compact", action="store_true")
        elif cmd == "formal":
            p.add_argument("--project", dest="project_name")
            p.add_argument("--file", dest="files", action="append", required=True)
        elif cmd == "audit-claims":
            p.add_argument("--id")
            p.add_argument("--source")
            p.add_argument("--mapping")
        elif cmd == "audit-manuscript":
            p.add_argument("--id", dest="manuscript_id")
            p.add_argument("--bib", action="append", default=[])
            p.add_argument("--log", dest="log_path")
            p.add_argument("--claims-map", dest="claims_map_path")
            p.add_argument("--forbidden-term", action="append", default=[])
        if cmd in ("apply", "sync"):
            p.add_argument("--at", type=int, required=True, help="预期检查点编号")
        if cmd == "apply" or cmd in validators:
            p.add_argument("--input", "--file", type=Path, help="默认由标准输入接收 JSON")
        if cmd == "apply":
            p.add_argument("--approve-sha256", action="append", default=[])
            p.add_argument("--reference", action="append", default=[], help="scope 指定参考文件或目录，可重复")
            p.add_argument("--dry-run", action="store_true", help="只在内存中预演事件，不复跑或归档")
            p.add_argument("--plan", action="store_true", help="成功后只返回同一版本的调度计划和证据数")
    return parser


def parse_events_payload(text):
    text = text.lstrip("\ufeff")
    try:
        data = parse(text)
    except json.JSONDecodeError:
        lines = [(i, line) for i, line in enumerate(text.splitlines(), 1) if line.strip()]
        if len(lines) < 2:
            raise
        data = []
        for i, line in lines:
            try:
                event = parse(line)
                require(isinstance(event, dict), "需要事件对象")
            except ValueError as exc:
                error = WorkflowError(f"JSONL 第 {i} 行: {exc}", "E_INPUT_JSONL", field=f"line[{i}]")
                error.event, error.op = len(data)+1, None
                raise error from exc
            data.append(event)
    events = data if isinstance(data, list) else [data]
    require(events, "需要非空事件或事件数组", "E_INPUT_EMPTY")
    for index, item in enumerate(events, 1):
        if not isinstance(item, dict):
            error = WorkflowError("需要事件对象", "E_INPUT_EVENT", field=f"events[{index-1}]")
            error.event, error.op = index, None
            raise error
    return events


def main():
    validators = {
        "library": lambda data: library.index(Path("library"), data),
        "advise-venue": advise_venue,
        "rank-venues": lambda data: rank_venues(data, stamp()),
        "rank": lambda data: {"topics": rank(data)},
        "novelty": novelty,
        "numeric": numeric,
        "bound": bound,
        "lattice": lattice,
        "crypto": crypto,
        "screen": screen_routes,
    }
    args = _build_parser(validators).parse_args()
    try:
        result = run_command(args, validators)
    except ERRORS as exc:
        exc.command = args.cmd
        raise
    if not result.get("ok", True) and not isinstance(result.get("error"), dict):
        message = "、".join(map(str, result.get("issues", []))) or "检查未通过"
        result["error"] = diagnostic(ValueError(message), args.cmd).detail
    return result


def run_command(args, validators):
    cmd, base = args.cmd, args.root
    if cmd == "apply" or cmd in validators:
        payload = (args.input.read_text(encoding="utf-8-sig") if args.input else
                   sys.stdin.buffer.read().decode("utf-8-sig") if hasattr(sys.stdin, "buffer") else sys.stdin.read())
        data = parse_events_payload(payload) if cmd == "apply" else parse(payload)
        if cmd in validators:
            result = validators[cmd](data)
            if cmd == "numeric":
                result["ok"] = result["verdict"] == "pass"
            return result
        return execute(
            base,
            args.name,
            cmd,
            args.at,
            data if isinstance(data, list) else [data],
            with_plan=args.plan,
            dry_run=args.dry_run,
            references=args.reference,
            approved=args.approve_sha256,
        )
    if cmd == "verify-bundle":
        return verify_bundle(
            args.folder, dict(internal=args.internal, anonymous=args.anonymous), args.approve_sha256
        )
    if cmd == "library-attach":
        status = execute(base, args.name, "status")
        require(status["ok"], "证据或视图异常")
        state = status["state"]
        require(state["phase"] in ("discover", "choose", "research", "paused"), "请先 reopen 回研究阶段补读")
        event, sha = library.attachment(project(base, args.name), state, args.source, args.pdf)
        affected = [k for k, n in state["nodes"].items() if k.startswith("C") and not n.get("withdrawn")
                    and (args.source in _closure_deps(state, [k]) or args.source in n["novelty"]["sources"])]
        out = execute(base, args.name, "apply", at=status["rev"], actions=[event])
        out.update(source=event["id"], sha256=sha, affected_claims=affected,
                   next="人工补读并对受影响主张增量查新，升版引用；旧证据仍保留")
        return out
    if cmd in ("venue-list", "venue-show", "venue-check", "template-check"):
        from crypto_checks.venue_library import catalog, show, venue_check, template_check
        if cmd == "venue-list":
            return dict(ok=True, version=2, venues=sorted(catalog()), scope="起草目录，非当届政策")
        if cmd == "venue-show":
            return show(args.venue, args.edition)
        root = project(base, args.name)
        with locked(root, False):
            _, state, _, issues, _ = load_checked(root)
            require(not issues and state.get("venue"), "证据异常或尚未锁定目标")
            if cmd == "venue-check":
                return venue_check(state["venue"], stamp())
            node = state["nodes"].get(state.get("manuscript"), {})
            source = args.source or node.get("source") or state.get("preflight", {}).get("source")
            require(source, "请指定 --source")
            cache = DiagnosticCache(root, cmd, state["venue"], not args.no_cache)
            result = template_check(root, source, state["venue"], publication._expand_tex(root, source), cache=cache)
            return dict(result, cache=cache.stats())
    if cmd == "generate-tables":
        from crypto_checks.table_generation import generate
        root = project(base, args.name)
        with locked(root, not args.check):
            _, state, _, issues, _ = load_checked(root)
            require(not issues, "、".join(issues))
            if args.source:
                evidence(root, args.source)
            result = generate(root, state, args.mapping, write=not args.check, source=args.source)
            require(result["files"], "无已复跑且具有比较协议的映射实验")
            return result
    if cmd == "audit-experiments":
        from crypto_checks.experiment_audit import audit_experiment
        root = project(base, args.name)
        with locked(root, False):
            _, state, _, issues, _ = load_checked(root)
            require(not issues, "、".join(issues))
            cache = DiagnosticCache(root, cmd, enabled=not args.no_cache)
            reports, warnings = {}, []
            for key, node in state["nodes"].items():
                if key.startswith("X") and not node.get("withdrawn"):
                    exp = node.get("experiment", {})
                    if "measurement" in exp:
                        inputs = [exp, evidence(root, exp["baseline_config"]), evidence(root, exp["output"])]
                        reports[key] = cache.get("aggregates", inputs, lambda: audit_experiment(root, exp))
                    else:
                        warnings.append(f"{key}: 无结构化比较协议")
            return dict(ok=True, reports=reports, warnings=warnings, cache=cache.stats())
    if cmd == "audit-assumptions":
        from crypto_checks.assumption_registry import audit_assumptions
        status = execute(base, args.name, "status")
        require(status["ok"], "证据或检查点异常")
        return audit_assumptions(status["state"]["nodes"])
    if cmd == "audit-claims":
        root = project(base, args.name)
        with locked(root, False):
            _, state, _, issues, _ = load_checked(root)
            require(not issues, "、".join(issues))
            if args.source or args.mapping:
                require(args.source and args.mapping and not args.id and state["writing"], "须同时指定在写源码与映射")
                return publication.trace_claims(root, state, vars(args), state["writing"]["claims"])
            node = state["nodes"].get(args.id or state["manuscript"])
            require(node and node.get("preflight") and not node.get("withdrawn"), "缺有效稿件")
            return publication.trace_claims(root, state, node["preflight"], [k for k in node["deps"] if k.startswith("C")])
    if cmd in ("tasks", "recover", "retry-plan"):
        return task_report(base, args.name, cmd, getattr(args, "at", None))
    if cmd in ("metrics", "proof-graph", "cost-report"):
        status = execute(base, args.name, "metrics")
        require(status["ok"], "项目证据或视图不一致")
        state = status["state"]
        if cmd == "proof-graph":
            from crypto_checks.proof_graph import proof_graph
            return dict(rev=status["rev"], **proof_graph(state, args.id))
        from engine.efficiency import cost_report
        costs = cost_report(state, status["task_events"])
        if cmd == "cost-report":
            return dict(rev=status["rev"], **costs)
        reports = [node for key, node in state["nodes"].items() if key.startswith("M")]
        ledger = state.get("assertions", {})
        usage = task_usage(state)
        cur_node = state["nodes"].get(state["manuscript"], {})
        return dict(
            ok=True,
            rev=status["rev"],
            reported_usage=usage or None,
            efficiency=costs,
            counts=status["counts"],
            reported_input_tokens=sum(g["input_tokens"] or 0 for g in usage.values())
                if any(g["input_tokens_reported"] for g in usage.values()) else None,
            reported_output_tokens=sum(g["output_tokens"] or 0 for g in usage.values())
                if any(g["output_tokens_reported"] for g in usage.values()) else None,
            failure_ledger=state.get("failure_ledger") or None,
            quality=dict(
                manuscripts=len(reports),
                withdrawn=sum("withdrawn" in m for m in reports),
                reviews=sum(len(m["reviews"]) for m in reports),
                carried_reviews=sum(len(m.get("carried_reviews") or {}) for m in reports),
                unresolved_current=[
                    role for role, rev in effective_reviews(cur_node).items() if not rev["cleared"]
                ],
                assertions={
                    v: sum(a["result"]["verdict"] == v for a in ledger.values())
                    for v in ("pass", "fail", "unknown")
                },
                assessment=(state["final"] or {}).get("assessment"),
                human_review=(state["final"] or {}).get("human_review"),
            ),
        )
    if cmd == "library-show":
        return library.lookup(Path("library"), args.alias)
    if cmd == "library-cache":
        return library.cache(Path("library"), args.alias, args.version, args.source, args.licensed)
    if cmd == "repair-scope":
        status = execute(base, args.name, "status")
        require(status["ok"], "检查点不一致")
        return repair_scope(status["state"], args.id)
    if cmd == "library-impact":
        entry = library.lookup(Path("library"), args.alias)
        if args.also:
            return {
                "projects": {
                    name: library_impact(base, name, entry, args.version)
                    for name in dict.fromkeys([args.name] + args.also)
                }
            }
        return library_impact(base, args.name, entry, args.version)
    if cmd == "package":
        return package(base, args.name, args.output, args.approve_sha256)
    if cmd == "doctor":
        return publication.doctor(args.formal, args.cache, args.require_references)
    if cmd in ("audit-structure", "preflight-manuscript"):
        root = project(base, args.name)
        status = execute(base, args.name, "status")
        require(status["ok"] and status["state"].get("venue"), "检查点异常或尚未锁定目标")
        state = status["state"]
        if cmd == "audit-structure":
            return publication.structure(root, args.source, state["venue"]["policy"], outline=state.get("outline"))
        cache = DiagnosticCache(root, cmd, state["venue"]["policy"], not args.no_cache)
        return publication.preflight(root, state, vars(args), args.forbidden_term, strict=True, cache=cache)
    if cmd == "reproduce":
        return reproduce(base, args.name, args.id, args.approve_sha256, args.restrict_project)
    if cmd == "list":
        require(not base.is_symlink(), "不可使用链接目录")
        return {
            "projects": sorted(
                p.name for p in base.glob("*") if p.is_dir() and not p.is_symlink() and (p / JOURNAL).is_file()
            )
        }
    if cmd == "references":
        return discover_references()
    if cmd == "init":
        result = make(base, args.name)
        if not args.no_default_references:
            discovery = discover_references()
            if discovery["candidates"] or discovery["skipped"]:
                result["reference_discovery"] = discovery
        return result
    if cmd == "pack-expand":
        at = args.at if args.at is not None else execute(base, args.name, "verify")["rev"]
        event = dict(op="pack_expand", task_id=args.task, path=args.input, reason=args.reason)
        if not args.output:
            return execute(base, args.name, cmd, at=at, actions=[event])
        root = project(base, args.name)
        folder = args.output.resolve()
        require(folder.is_dir() and not folder.is_relative_to(root), "仅可写入项目外已有隔离目录")
        path = Path(args.input)
        require(path.parts and not path.anchor and path.as_posix() == args.input
                and not any(part.startswith(".") or ":" in part for part in path.parts), "非法补件路径")
        dest = folder / path
        require(dest.resolve() == dest and not dest.exists(), "补件目标已存在或路径含链接")
        result = execute(base, args.name, cmd, at=at, actions=[event])
        data = result.pop("content")
        raw = base64.b64decode(data) if result.pop("encoding") == "base64" else data.encode("utf8")
        dest.parent.mkdir(parents=True, exist_ok=True)
        require(dest.resolve() == dest, "补件路径发生变化")
        with dest.open("xb") as stream:
            stream.write(raw)
        dest.chmod(0o400)
        return dict(result, output=str(dest))
    if cmd == "plan":
        result = plan(base, args.name)
        if args.compact and result.get("ok"):
            result.pop("reported_usage", None)
            if "shadow" in result:
                result["shadow"].pop("history", None)
            for task in result.get("tasks", []):
                if task.get("pack_cmd"):
                    task["pack_cmd"] += " --compact"
        return result
    if cmd == "pack":
        result = pack(
            base,
            args.name,
            args.role,
            round_id=args.round_id,
            route=args.route,
            target=args.target,
            referee_role=args.referee_role,
            all_roles=args.all_roles,
            premises=args.premise,
            output=args.output,
        )
        if args.compact and result.get("ok"):
            if args.all_roles:
                result["packets"] = {r: compact_packet(p) for r, p in result["packets"].items()}
            else:
                result = compact_packet(result)
        return result
    if cmd == "formal":
        scan_root = project(base, args.project_name) if args.project_name else Path.cwd()
        return audit_formal_files(scan_root, args.files)
    if cmd == "audit-manuscript":
        return audit_manuscript(
            base,
            args.name,
            manuscript_id=args.manuscript_id,
            bib_paths=args.bib,
            log_path=args.log_path,
            claims_map_path=args.claims_map_path,
            use_cache=not args.no_cache,
            forbidden_terms=args.forbidden_term,
        )
    return execute(base, args.name, cmd, getattr(args, "at", None))


if __name__ == "__main__":
    try:
        output = main()
        print(encode(output))
        sys.exit(0 if output.get("ok", True) else 1)
    except ERRORS as error:
        cmd = getattr(error, "command", "")
        result = failure(error, cmd)
        if "--dry-run" in sys.argv:
            result.update(dry_run=True, persisted=False)
        print(encode(result), file=sys.stderr)
        sys.exit(2)
