"""Local, model-free project journal and evidence checks for AI agent clients."""

import argparse
import hashlib
import sys
import tempfile
from copy import deepcopy
from pathlib import Path

import library
import publication
from archives import build_archives, library_impact, manifests, package, reproduce, run_experiment, verify_bundle
from checks import (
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
from engine import (
    CURRENT_CONTRACT,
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
    """Under contract 5, deterministically diff revised manuscript against its predecessor for safe carry-over."""
    if not s.get("revisions") or "revision_diff" in action:
        return action
    claims = set((s.get("writing") or {}).get("claims") or [])
    venue_ver = (s.get("writing") or {}).get("venue")
    prev_id, prev_node = None, None
    for mid, node in reversed(s["nodes"].items()):
        if mid.startswith("M") and not node.get("withdrawn"):
            if (
                node.get("venue") == venue_ver
                and {k for k in node["deps"] if k.startswith("C")} == claims
            ):
                prev_id, prev_node = mid, node
            break
    if not prev_id:
        return action
    diff = publication.manuscript_diff(
        root,
        prev_node["source"],
        action["source"],
        old_mapping=prev_node.get("preflight", {}).get("mapping"),
        new_mapping=(s.get("preflight") or {}).get("mapping"),
    )
    diff["previous_manuscript"] = prev_id
    updated = dict(action, revision_diff=diff)
    if not diff["math_or_cite_changed"] and "carried_reviews" not in action:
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


def execute(base, name, command, at=None, actions=None, *, with_plan=False, references=(), approved=()):
    root = project(base, name)
    writing = command in ("apply", "sync")
    with locked(root, writing):
        j, s, files = load(root)
        view = root / VIEW
        require(not view.is_symlink(), "STATE.md 不可为符号链接")
        issues = inspect(root, files)
        matches = view.is_file() and view.read_text(encoding="utf-8") == render(j, s)
        skipped = []
        if writing:
            require(at == len(j["events"]), "检查点已变化，先重新读取 status")
            require(not issues, "证据异常，先恢复原文件 " + "、".join(issues))
            if command == "apply":
                require(matches, "STATE.md 缺失或与日志不一致，请先核对后 sync")
                require(isinstance(actions, list) and actions, "需要非空事件或事件数组")
                if references:
                    require(len(actions) == 1, "--reference 只适用于单个 scope 事件")
                    actions, skipped = reference_actions(root, s, files, actions[0], references)
                commits = [
                    a
                    for a in actions
                    if isinstance(a, dict) and a.get("op") == "task" and a.get("status") == "committed"
                ]
                if commits:
                    require(len(commits) == 1 and actions[0] == commits[0], "提交回执须位于批次首位")
                    current = s.get("tasks", {}).get(commits[0].get("task_id"))
                    require(current and current["status"] in ("validated", "committed"), "缺已验证回执")
                    proposed = current["receipt"]["proposed_events"]
                    require(encode(actions[1:]) == encode(proposed), "须显式核准并逐项提交已验证的提议")
                    if current["status"] == "committed":
                        actions = actions[:1]
                for action in actions:
                    names = set()
                    now = stamp()
                    require(isinstance(action, dict), "需要事件对象")
                    op = action.get("op")
                    if op == "rerun":
                        fields(action, "op id")
                        require(len(actions) == 1, "复跑须单独提交以保存失败版本")
                        key = action["id"]
                        exp = validate_rerun(s, key)
                        sha = files[exp["script"]]
                        require(sha in approved, "请独立授权此脚本摘要")
                        result = run_experiment(root, files, key, exp, sha)
                        action = dict(action, result=result, script_digest=sha)
                    elif op == "task":
                        previous = s.get("tasks", {}).get(action["task_id"])
                        if previous and previous["status"] == action["status"]:
                            last = next(
                                r["action"]
                                for r in reversed(j["events"])
                                if r["action"].get("task_id") == action["task_id"]
                            )
                            if action["status"] == "planned" and "resources" in last:
                                action = dict(action, resources=last["resources"])
                            require(last == action, "重复回执内容冲突")
                            continue
                        if action["status"] not in ("failed", "invalid"):
                            task = previous or action
                            packet = task_packet(root, s, files, **task["request"])
                            if action["status"] == "planned":
                                require(action["attempt"] == packet["attempt"], "尝试号不连续")
                                action = dict(
                                    action,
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
                                    if proposed.get("op") in ("review", "outline_review", "significance", "finish"):
                                        require(
                                            proposed["report"]["context"] == task["context"]
                                            and proposed["report"]["file"] in receipt["evidence_files"],
                                            "提议的复核证据与回执不符",
                                        )
                                paths = action["receipt"]["evidence_files"]
                                require(not set(paths).intersection(packet["inputs"]), "回执不能复用输入")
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
                        result = publication.preflight(root, s, item)
                        require(result["ok"], "、".join(result["issues"]))
                        if op == "preflight":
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
                        if s["venue"]["policy"]["kind"] != "internal":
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
                        require(
                            all(files[e["script"]] in approved for e in experiments.values()),
                            "终审解压复跑需逐项授权脚本摘要",
                        )
                        candidate = deepcopy(s)
                        apply(candidate, deepcopy(action), lambda _: None, now=now, checking_archives=True)
                        with tempfile.TemporaryDirectory() as tmp:
                            receipt = build_archives(root, candidate, {**files, **extra}, experiments, Path(tmp))
                            require(receipt["ok"], "解压复跑失败，拒绝终审")
                            action = dict(action, archive_check=receipt)
                    apply(s, deepcopy(action), names.add, now=now, contract=CURRENT_CONTRACT)
                    sealed = {k: evidence(root, k) for k in sorted(names)}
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
                require(not inspect(root, files), "写入期间证据发生变化")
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
        result = summary(j, s)
        result.update(ok=not issues, issues=issues, evidence=len(files))
        if command == "apply" and actions and actions[-1].get("op") == "rerun":
            result["rerun"] = s["reruns"][actions[-1]["id"]]
        if s["final"] and "assessment" in s["final"]:
            result.update(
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
        if command == "apply" and references:
            result.update(references=s["scope"]["references"], skipped=skipped)
        if command == "apply" and with_plan and not issues and not legacy:
            if "rerun" in result:
                dispatch["rerun"] = result["rerun"]
            if references:
                dispatch.update(references=s["scope"]["references"], skipped=skipped)
            dispatch.update(ok=True, rev=result["rev"], evidence=len(files))
            return dispatch
        if command == "status":
            result["state"] = s
        return result


def recovery_plan(root, state, files):
    out = build_plan(state, stamp())
    for key, resume in out.get("resume", {}).items():
        current = state["tasks"][key]
        try:
            packet = task_packet(root, state, files, **current["request"])
            require(
                packet["input_digest"] == current["input_digest"]
                and current["context"] not in packet["excluded_contexts"],
                "输入或隔离上下文变化",
            )
        except (ValueError, KeyError, OSError) as exc:
            resume.update(next_status="invalid", reason=str(exc))
        if resume["next_status"] == "committed":
            resume["proposed_events"] = current["receipt"]["proposed_events"]
    return out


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
):
    root = project(base, name)
    with locked(root, False):
        j, s, files, issues, _ = load_checked(root)
        if issues:
            return {"ok": False, "project": s["project"], "rev": len(j["events"]), "issues": issues}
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


def task_packet(root, s, files, **request):
    premises = request.pop("premises", ())
    role = request["role"]
    packet = build_pack(s, **request)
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
        sha = evidence(root, path)
        if path in files:
            require(files[path] == sha, f"冻结输入已变化 {path}")
        hashes[path] = sha

    # Prevent forbidden reviews/notes/sibling drafts from leaking into isolated packets.
    if role in ("scout", "significance", "proof", "adversary", "cross", "novelty", "referee", "lemma", "outline_review"):
        forbidden = set()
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
        for rnd in list(s["rounds"].values()) + [s["active"]]:
            for label, step_item in (rnd or {}).get("steps", {}).items():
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
        blocked.update(digest(root / fname) for fname in (VIEW, JOURNAL))
        require(not blocked.intersection(hashes.values()), "必要输入与禁用内容冲突")

    repository = Path(__file__).resolve().parents[1]
    packet["guidance"] = {
        path: digest(repository / path) for path in [packet["prompt"], *packet["domain_guides"]]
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
        if claims_map_path is not None:
            evidence(root, claims_map_path)
            cmap = parse((root / claims_map_path).read_text(encoding="utf-8"))
        res = audit_manuscript_files(
            root,
            node["source"],
            pdf_path=node["pdf"],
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
        for dep in node.get("deps", []):
            if s["nodes"].get(dep, {}).get("withdrawn"):
                res["issues"].append(f"稿件依赖的主张已撤回: {dep}")
        res["ok"] = not res["issues"]
        res.update(project=s["project"], rev=len(j["events"]), manuscript=mid)
        return res


def _build_parser(validators):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("runs"), help="研究项目父目录")
    sub = parser.add_subparsers(dest="cmd", required=True)
    no_name_cmds = {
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
        "verify-bundle",
        "metrics",
        "library-show",
        "library-cache",
        "library-impact",
        "repair-scope",
        "package",
        "doctor",
        "audit-structure",
        "preflight-manuscript",
        "reproduce",
        "init",
        "references",
        "status",
        "verify",
        "plan",
        "pack",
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
                for option in ("pdf", "log", "mapping"):
                    p.add_argument("--" + option, required=True)
                p.add_argument("--forbidden-term", action="append", default=[])
        elif cmd == "reproduce":
            p.add_argument("--restrict-project", action="store_true")
            p.add_argument("--id", required=True)
            p.add_argument("--approve-sha256", required=True)
        elif cmd == "init":
            p.add_argument("--no-default-references", action="store_true", help="不检查当前目录下的 references/")
        elif cmd == "pack":
            p.add_argument("--premise", action="append", default=[])
            p.add_argument("--output", type=Path)
            p.add_argument("--role", required=True, choices=sorted(ROLE_PROMPTS))
            p.add_argument("--round", dest="round_id")
            p.add_argument("--route")
            p.add_argument("--target")
            p.add_argument("--referee-role")
        elif cmd == "formal":
            p.add_argument("--project", dest="project_name")
            p.add_argument("--file", dest="files", action="append", required=True)
        elif cmd == "audit-manuscript":
            p.add_argument("--id", dest="manuscript_id")
            p.add_argument("--bib", action="append", default=[])
            p.add_argument("--log", dest="log_path")
            p.add_argument("--claims-map", dest="claims_map_path")
            p.add_argument("--forbidden-term", action="append", default=[])
        if cmd in ("apply", "sync"):
            p.add_argument("--at", type=int, required=True, help="预期检查点编号")
        if cmd == "apply" or cmd in validators:
            p.add_argument("--input", type=Path, help="默认由标准输入接收 JSON")
        if cmd == "apply":
            p.add_argument("--approve-sha256", action="append", default=[])
            p.add_argument("--reference", action="append", default=[], help="scope 指定参考文件或目录，可重复")
            p.add_argument("--plan", action="store_true", help="成功后只返回同一版本的调度计划和证据数")
    return parser


def main():
    validators = {
        "library": lambda data: library.index(Path("library"), data),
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
    cmd, base = args.cmd, args.root
    if cmd == "apply" or cmd in validators:
        data = parse(args.input.read_text(encoding="utf-8") if args.input else sys.stdin.read())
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
            references=args.reference,
            approved=args.approve_sha256,
        )
    if cmd == "verify-bundle":
        return verify_bundle(
            args.folder, dict(internal=args.internal, anonymous=args.anonymous), args.approve_sha256
        )
    if cmd == "metrics":
        status = execute(base, args.name, "status")
        require(status["ok"], "项目证据或视图不一致")
        state = status["state"]
        reports = [node for key, node in state["nodes"].items() if key.startswith("M")]
        ledger = state.get("assertions", {})
        usage = task_usage(state)
        cur_node = state["nodes"].get(state["manuscript"], {})
        return dict(
            ok=True,
            rev=status["rev"],
            reported_usage=usage or None,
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
        return publication.preflight(root, state, vars(args), args.forbidden_term)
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
    if cmd == "plan":
        return plan(base, args.name)
    if cmd == "pack":
        return pack(
            base,
            args.name,
            args.role,
            round_id=args.round_id,
            route=args.route,
            target=args.target,
            referee_role=args.referee_role,
            premises=args.premise,
            output=args.output,
        )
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
            forbidden_terms=args.forbidden_term,
        )
    return execute(base, args.name, cmd, getattr(args, "at", None))


if __name__ == "__main__":
    try:
        output = main()
        print(encode(output))
        sys.exit(0 if output.get("ok", True) else 1)
    except (ValueError, TypeError, OSError, KeyError, RecursionError, AttributeError) as error:
        print(encode({"ok": False, "error": str(error)}), file=sys.stderr)
        sys.exit(2)
