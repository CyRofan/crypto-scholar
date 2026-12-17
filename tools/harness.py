"""Local, model-free project journal and evidence checks for AI agent clients."""

import argparse
import publication
import hashlib
import json
import os
import shutil
import re
import sys
import tempfile
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime
from pathlib import Path

from checks import (
    audit_formal_files,
    audit_manuscript_files,
    bound,
    crypto,
    compare_output,
    digest,
    evidence,
    fields,
    lattice,
    novelty,
    numeric,
    rank,
    rank_venues,
    screen_routes,
    require,
    unique,
)
from workflow import (
    PHASE,
    ROLE_PROMPTS,
    apply,
    build_pack,
    build_plan,
    task_usage,
    validate_rerun,
    validate_proposal,
    expected_steps,
    initial,
    unresolved,
)

JOURNAL = ".harness.json"
VIEW = "STATE.md"
FORMAT = 1


def parse(text):
    return json.loads(text, object_pairs_hook=unique)


def encode(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, allow_nan=False)


def checksum(data):
    return hashlib.sha256(encode(data).encode()).hexdigest()


def stamp():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def atomic(path, text):
    require(not path.is_symlink(), f"拒绝写入链接 {path.name}")
    with tempfile.NamedTemporaryFile("w", dir=path.parent, encoding="utf-8", delete=False) as f:
        temp = Path(f.name)
        try:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            f.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


@contextmanager
def locked(root, writing):
    lock = root / ".lock"
    require(lock.is_file() and not lock.is_symlink(), "未初始化或锁文件异常")
    if os.name == "nt":
        import msvcrt

        # Windows msvcrt only provides exclusive byte-range locks; open r+b and unlock explicitly.
        with lock.open("r+b") as stream:
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        import fcntl

        with lock.open("r+b" if writing else "rb") as stream:
            fcntl.flock(stream, fcntl.LOCK_EX if writing else fcntl.LOCK_SH)
            yield


def project(base, name):
    require(
        re.fullmatch(r"[\w][\w.-]{0,95}", name) and not name.endswith("."),
        "项目名用中文、字母、数字、下划线、点或连字符，不含目录",
    )
    root = base.resolve() / name
    require(not base.is_symlink() and not root.is_symlink(), "项目路径不能使用符号链接")
    return root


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


def load(root):
    file = root / JOURNAL
    require(file.is_file() and not file.is_symlink(), "缺少项目日志，拒绝覆盖旧项目")
    journal = parse(file.read_text(encoding="utf-8"))
    fields(journal, "header events tip")
    head = journal["header"]
    fields(head, "format name created")
    require(head["format"] == FORMAT and head["name"] == root.name, "日志格式或项目名不符")
    require(isinstance(journal["events"], list), "事件日志异常")
    tip = checksum(head)
    s = initial(root.name)
    files = {}
    for index, record in enumerate(journal["events"], 1):
        fields(record, "rev time action files prev", "contract")
        version = record.get("contract", 1)
        require(type(version) is int and version in (1, 2, 3, 4), "无法识别研究日志版本")
        require(record["rev"] == index and record["prev"] == tip, f"检查点链断裂 #{index}")
        names = set()
        apply(
            s,
            deepcopy(record["action"]),
            names.add,
            now=record["time"],
            contract=version,
            replay=version == 1,
        )
        require(
            isinstance(record["files"], dict) and set(record["files"]) == names,
            f"证据索引不匹配 #{index}",
        )
        for name, expected in record["files"].items():
            require(files.setdefault(name, expected) == expected, f"证据版本冲突 {name}")
        tip = checksum(record)
    require(tip == journal["tip"], "检查点校验失败，请从备份恢复日志")
    return journal, s, files


def inspect(root, files):
    issues = []
    for name, expected in files.items():
        try:
            if evidence(root, name) != expected:
                issues.append(f"证据内容变化 {name}")
        except (ValueError, OSError) as exc:
            issues.append(str(exc))
    return issues


def next_action(s):
    phase = s["phase"]
    if phase != "research":
        return {
            "discover": "扫描文献，提交候选表",
            "choose": "等用户选题",
            "paused": (s["pause"] or {}).get("reason"),
            "writing": "按已核目标编译并冻结稿件",
            "review": "补齐审稿、返修或最终审计",
            "ready": "等待作者审核，不自动投递",
            "ended": "已终止",
        }[phase]
    if s["active"]:
        r = s["active"]
        todo = [label for label in expected_steps(r) if label not in r["steps"]]
        return "续接 " + r["id"] + " " + (", ".join(todo) or "结算")
    max_rounds = s["config"]["max_rounds"]
    if s["used"] >= max_rounds:
        return "可整理已达标成果。如需新研究，等用户明确继续"
    if s["stalled"] >= 2:
        return "连续无进展，先诊断并给出可区分的新检验，否则暂停"
    return "核对成果或签发下一轮"


def summary(j, s):
    events = j["events"]
    cfg = s["config"]
    return {
        "project": s["project"],
        "rev": len(events),
        "phase": PHASE[s["phase"]],
        "mode": cfg["mode"],
        "last": events[-1]["time"] if events else j["header"]["created"],
        "scope": s.get("scope"),
        "topic": (s["selection"] or {}).get("topic"),
        "batch": s["batch"],
        "used": s["used"],
        "max_rounds": cfg["max_rounds"],
        "max_routes": cfg["max_routes"],
        "max_revisions": cfg["max_revisions"],
        "remaining": max(0, cfg["max_rounds"] - s["used"]),
        "total": s["total"],
        "stalled": s["stalled"],
        "open_questions": unresolved(s) if s["selection"] else [],
        "next": next_action(s),
        "note": s["note"],
    }


def render(j, s):
    out = summary(j, s)
    cfg = s["config"]
    mode_label = "全自动（选定后自动推进至审稿交付）" if cfg["mode"] == "autonomous" else "分批确认"
    lines = [
        f"# {s['project']} · 检查点 {out['rev']}",
        "",
        "此文件从项目日志生成。用 note 更新交接，换端后先运行 verify。",
        "",
        f"- {out['last']}　阶段 **{out['phase']}** · 模式 **{mode_label}**",
        f"- 第 {s['batch']} 批，已用 {s['used']}/{cfg['max_rounds']}，余 {out['remaining']}，最多 {cfg['max_routes']} 路线/轮，累计 {s['total']} 轮",
        f"- 连续无进展 {s['stalled']} 轮，文字修订 {s['revisions']}/{cfg['max_revisions']} 次",
        f"- 下一步　{out['next']}",
        f"- 协调器交接　{s['note'] or '无'}",
        "",
    ]
    if s.get("scope"):
        sc = s["scope"]
        heading = sc["domain"] + (f" / {sc['focus']}" if sc.get("focus") else "")
        lines.extend([f"## 研究范围　{heading}", ""])
        if sc.get("references"):
            lines.append(f"- 指定参考文献　{', '.join(sc['references'])}")
        if sc.get("profiles"):
            lines.append(f"- 领域画像　{', '.join(sc['profiles'])}")
        if sc.get("constraints"):
            lines.append(f"- 约束边界　{sc['constraints']}")
        if sc.get("checklists"):
            lines.append(f"- 专项必查　{'；'.join(sc['checklists'])}")
        lines.extend([f"- 用户要求　{sc['user']}", ""])
    if s["selection"]:
        t = s["selection"]
        lines.extend(
            [
                f"## {t['topic']}　{t['commitment']}",
                "",
                f"- 用户选择　{t['user']}",
                f"- 初步投稿方向　{t['target']}",
            ]
        )
    for t in s["topics"]:
        lines.append(
            f"- {t['id']}　{t['title']} · {t['score']} 分 · {t['excluded'] or '推荐'} · {t['file']}"
        )
    if s["questions"]:
        lines.extend(["", "## 查新疑点", ""])
        for key, q in s["questions"].items():
            lines.append(
                f"- {key} ({q['topic']}) {q['detail']} · {q['round'] or '未用额度'} · "
                f"{q.get('resolution', '未解除')}"
            )
    if s["subgoals"]:
        lines.extend(["", "## 证明子目标树", ""])
        for gid in sorted(s["subgoals"]):
            g = s["subgoals"][gid]
            parts = [f"{gid} [{g['status']}] {g['title']}"]
            if g.get("parent"):
                parts.append(f"父目标 {g['parent']}")
            if g.get("evidence"):
                parts.append(f"证据 {g['evidence']}")
            if g.get("note"):
                parts.append(g["note"])
            lines.append("- " + " · ".join(parts))
    if s["directives"]["prover"] or s["directives"]["verifier"]:
        lines.extend(["", "## 过程级适配指令（Process Advisor）", ""])
        for item in s["directives"]["prover"]:
            lines.append(f"- [prover] {item}")
        for item in s["directives"]["verifier"]:
            lines.append(f"- [verifier] {item}")
    lines.extend(["", "## 活跃工作与证据", ""])
    for key in ("active", "pause", "writing", "manuscript", "final"):
        if s[key]:
            lines.append(f"- {key}　{encode(s[key])}")
    for key, value in s["nodes"].items():
        status = "暂停引用 " + encode(value["withdrawn"]) if value.get("withdrawn") else "已登记"
        lines.append(
            f"- {key}　{status} · 依赖 {', '.join(value['deps']) or '无'} · "
            f"{value.get('file') or value.get('pdf')}"
        )
        if value.get("reviews"):
            lines.append("  - 审稿　" + encode(value["reviews"]))
    lines.extend(["", "## 最近事件", ""])
    for event in j["events"][-5:]:
        lines.append(
            f"- #{event['rev']}　{event['action']['op']}　"
            f"{event['action'].get('reason', '')}　{', '.join(event['files'])}"
        )
    return "\n".join(lines) + "\n"


REFERENCE_TYPES = {".pdf", ".md", ".txt", ".tex", ".bib", ".docx", ".html", ".htm", ".epub", ".rtf"}


def reference_file(item):
    return (
        not item.name.startswith((".", "~$"))
        and not item.is_symlink()
        and item.suffix.lower() in REFERENCE_TYPES
        and item.is_file()
    )


def discover_references():
    """Return coordinator-only candidates. Relevance depends on the user's goal."""
    folder = Path("references")
    candidates, skipped, duplicates, seen = [], [], {}, {}
    result = {"candidates": candidates, "skipped": skipped, "duplicates": duplicates}
    try:
        if folder.is_symlink():
            skipped.append("references/")
            return result
        if not folder.exists():
            return result
        root = folder.resolve(strict=True)
        if root != Path.cwd() / folder:
            skipped.append("references/")
            return result
        for item in sorted(root.iterdir()):
            name = (folder / item.name).as_posix()
            try:
                if not reference_file(item):
                    skipped.append(name)
                    continue
                fingerprint = evidence(root, item.name)
            except (OSError, ValueError, RecursionError):
                skipped.append(name)
                continue
            if fingerprint in seen:
                duplicates[name] = seen[fingerprint]
            else:
                seen[fingerprint] = name
                candidates.append(name)
    except OSError:
        skipped.append("references/")
    return result


def reference_actions(root, state, files, action, paths):
    """Snapshot explicit inputs, then journal only normal register and scope events."""
    require(
        isinstance(action, dict) and action.get("op") == "scope", "--reference 只适用于单个 scope 事件"
    )
    require("references" not in action, "请使用 --reference 或已有来源编号，不能同时指定")
    apply(deepcopy(state), deepcopy(action), lambda _: None)
    sources = root / "sources"
    require(sources.is_dir() and sources.resolve() == sources, "来源目录缺失或包含链接")
    known, withdrawn, used = {}, set(), set()
    for key, node in state["nodes"].items():
        if key.startswith("S"):
            used.add(key.split("@")[0])
            fingerprint = files[node["file"]]
            if node.get("withdrawn"):
                withdrawn.add(fingerprint)
            else:
                known[fingerprint] = key
    serial = 1
    refs, events, skipped, copies = [], [], [], []
    for raw in paths:
        path = Path(raw)
        require(
            path.parts
            and not path.is_absolute()
            and all(not part.startswith(".") for part in path.parts),
            "请指定工作区内的文献文件或子目录",
        )
        path = Path.cwd() / path
        require(
            path.resolve(strict=True) == path and root not in path.parents and path != root,
            "参考文献不能使用链接或当前研究项目目录",
        )
        candidates = sorted(path.iterdir()) if path.is_dir() else [path]
        found = False
        for item in candidates:
            ext = item.suffix.lower()
            if not reference_file(item):
                skipped.append(item.name)
                continue
            found = True
            fingerprint = evidence(item.parent, item.name)
            key = known.get(fingerprint)
            if not key:
                require(fingerprint not in withdrawn, f"该文献已撤回，请核查版本 {item.name}")
                while f"S{serial:02d}" in used:
                    serial += 1
                key = f"S{serial:02d}@1"
                serial += 1
                known[fingerprint] = key
                dest = sources / (fingerprint + ext)
                copies.append((item, dest, fingerprint))
                events.append(
                    dict(
                        op="register",
                        id=key,
                        deps=[],
                        file=dest.relative_to(root).as_posix(),
                        location="用户提供的参考文献 " + item.name,
                    )
                )
            if key not in refs:
                refs.append(key)
        require(found, f"未找到可登记的参考文献 {path.name}")
    # All inputs are validated before copying. Never replace a frozen file.
    with tempfile.TemporaryDirectory(dir=sources) as staging:
        for item, dest, fingerprint in copies:
            if dest.exists() or dest.is_symlink():
                require(
                    not dest.is_symlink() and dest.is_file() and digest(dest) == fingerprint,
                    f"文献副本与原文不一致 {item.name}",
                )
                continue
            temp = Path(staging) / dest.name
            require(item.resolve(strict=True) == item, "参考文件路径发生变化")
            with item.open("rb") as src, temp.open("xb") as dst:
                shutil.copyfileobj(src, dst)
            require(digest(temp) == fingerprint, f"导入期间文件发生变化 {item.name}")
        for temp in Path(staging).iterdir():
            os.link(temp, sources / temp.name)
    return events + [dict(action, references=refs)], skipped


def execute(base, name, command, at=None, actions=None, *, with_plan=False, references=(), approved=()):
    root = project(base, name)
    writing = command in ("apply", "sync")
    with locked(root, writing):
        j, s, files = load(root)
        view = root / VIEW
        require(not view.is_symlink(), "STATE.md 不可为符号链接")
        issues = inspect(root, files)
        matches = view.is_file() and view.read_text(encoding="utf-8") == render(j, s)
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
                    if action.get("op") == "rerun":
                        fields(action, "op id")
                        require(len(actions) == 1, "复跑须单独提交以保存失败版本")
                        key = action["id"]
                        exp = validate_rerun(s, key)
                        sha = files[exp["script"]]
                        require(sha in approved, "请独立授权此脚本摘要")
                        result = run_experiment(root, files, key, exp, sha)
                        action = dict(action, result=result, script_digest=sha)
                    if action.get("op") == "task":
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
                                    if proposed.get("op") in (
                                        "review",
                                        "outline_review",
                                        "significance",
                                        "finish",
                                    ):
                                        require(
                                            proposed["report"]["context"] == task["context"]
                                            and proposed["report"]["file"] in receipt["evidence_files"],
                                            "提议的复核证据与回执不符",
                                        )
                                paths = action["receipt"]["evidence_files"]
                                require(
                                    not set(paths).intersection(packet["inputs"]), "回执不能复用输入"
                                )
                            require(
                                packet["input_digest"] == action["input_digest"]
                                and task["context"] not in packet["excluded_contexts"],
                                "过期任务或上下文污染",
                            )
                    if action.get("op") in ("preflight", "manuscript", "finish"):
                        item = (
                            action
                            if action["op"] == "preflight"
                            else (
                                s.get("preflight")
                                if action["op"] == "manuscript"
                                else s["nodes"].get(action.get("id"), {}).get("preflight")
                            )
                        )
                        require(item and s.get("venue") and s["writing"], "缺少有效预检输入")
                        result = publication.preflight(root, s, item)
                        require(result["ok"], "、".join(result["issues"]))
                        if action["op"] == "preflight":
                            action = dict(
                                action, checked=result["checked_files"], diagnostics=result["summary"]
                            )
                        else:
                            require(result["checked_files"] == item["checked"], "预检依赖变化")
                    if action["op"] in ("review", "finish"):
                        report_hash = evidence(root, action["report"]["file"])
                        if action["op"] == "review":
                            current = s["nodes"].get(action.get("id"), {}).get("preflight", {})
                            inputs = current.get("checked", []) + [
                                current.get("edits"),
                                current.get("mapping"),
                            ]
                            require(
                                report_hash not in {files[p] for p in inputs if p in files},
                                "审稿报告与预检输入重复",
                            )
                        prior = [
                            r["report"]["file"]
                            for n in s["nodes"].values()
                            for r in n.get("reviews", {}).values()
                        ]
                        prior.extend(
                            n["audit"]["report"]["file"] for n in s["nodes"].values() if n.get("audit")
                        )
                        require(all(report_hash != files[f] for f in prior), "报告内容重复，请独立复核")
                    if action["op"] == "finish":
                        require(
                            action.get("id") == s["manuscript"]
                            and all(
                                k in action
                                for k in (
                                    "summary",
                                    "disclosure",
                                    "policy_review",
                                    "responses",
                                    "assessment",
                                )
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
                        from workflow import _closure_deps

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
                        apply(
                            candidate, deepcopy(action), lambda _: None, now=now, checking_archives=True
                        )
                        with tempfile.TemporaryDirectory() as tmp:
                            receipt = build_archives(
                                root, candidate, {**files, **extra}, experiments, Path(tmp)
                            )
                            require(receipt["ok"], "解压复跑失败，拒绝终审")
                            action = dict(action, archive_check=receipt)
                    apply(s, deepcopy(action), names.add, now=now)
                    sealed = {k: evidence(root, k) for k in sorted(names)}
                    for k, value in sealed.items():
                        require(files.setdefault(k, value) == value, f"已冻结文件变化 {k}")
                    record = {
                        "rev": len(j["events"]) + 1,
                        "time": now,
                        "contract": 4,
                        "action": action,
                        "files": sealed,
                        "prev": j["tip"],
                    }
                    j["tip"] = checksum(record)
                    j["events"].append(record)
                require(not inspect(root, files), "写入期间证据发生变化")
                if with_plan:
                    # Compute before committing so a planning error cannot invite a duplicate write.
                    dispatch = recovery_plan(root, s, files)
                atomic(root / JOURNAL, encode(j) + "\n")
            # A crash between these two writes leaves a recoverable stale projection.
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
            if k.startswith("C")
            and not node.get("withdrawn")
            and not novelty(node["novelty"])["eligible"]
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
        j, s, files = load(root)
        view = root / VIEW
        require(not view.is_symlink(), "STATE.md 不可为符号链接")
        issues = inspect(root, files)
        if not (view.is_file() and view.read_text(encoding="utf-8") == render(j, s)):
            issues.append("STATE.md 缺失或与日志不一致，核对日志后使用 sync")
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
        j, s, files = load(root)
        view = root / VIEW
        require(not view.is_symlink(), "STATE.md 不可为符号链接")
        issues = inspect(root, files)
        if not (view.is_file() and view.read_text(encoding="utf-8") == render(j, s)):
            issues.append("STATE.md 缺失或与日志不一致，核对日志后使用 sync")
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
            packet["isolation"] = "read-only-copies"
        return packet


def task_packet(root, s, files, **request):
    role = request["role"]
    premises = request.pop("premises", ())
    packet = build_pack(s, **request)
    if premises:
        from workflow import valid, _closure_deps

        require(role == "lemma" and request.get("target") not in s["nodes"], "仅散件引理可指定独立前提")
        valid(s, premises, "SL")
        deps = _closure_deps(s, premises)
        valid(s, deps, "SL")
        packet["context"]["allowed_deps"] = deps
        packet["allowed_files"].extend(s["nodes"][k]["file"] for k in deps)
    if role == "lemma":
        require(request.get("target"), "引理复验须指定目标")
    if role in ("referee", "auditor") and request.get("target"):
        require(request["target"] == s["manuscript"], "只可对当前稿件派发评审")
    hashes = {p: evidence(root, p) for p in packet["allowed_files"]}
    if role in (
        "policy",
        "cross",
        "lemma",
        "novelty",
        "significance",
        "proof",
        "adversary",
        "referee",
        "outline_review",
    ):
        forbidden = {
            n["file"]
            for k, n in s["nodes"].items()
            if k.startswith("S") and n.get("kind", "public") != "public"
        }
        forbidden.update(v["report"]["file"] for v in s.get("significance", {}).values())
        forbidden.update(v["report"]["file"] for v in s.get("venues", {}).values())
        if s.get("approval"):
            forbidden.add(s["approval"]["report"]["file"])
        from workflow import _closure_deps

        for key, node in s["nodes"].items():
            if key.startswith("S") and any(
                dep[0] != "S" or s["nodes"][dep].get("kind", "public") != "public"
                for dep in _closure_deps(s, [key])
            ):
                forbidden.add(node["file"])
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
            for label, step in (rnd or {}).get("steps", {}).items():
                if role == "lemma" or not label.endswith(".draft"):
                    forbidden.add(step["file"])
        if role in ("proof", "adversary", "novelty", "significance"):
            needed = packet["context"].get("target")
            permitted = {needed.get("file")} if isinstance(needed, dict) else set()
            if role in ("proof", "adversary"):
                rnd = (
                    s["active"]
                    if not request.get("round_id")
                    else s["rounds"].get(request["round_id"], s["active"])
                )
                if rnd:
                    permitted.add(rnd["steps"].get(str(request.get("route")) + ".draft", {}).get("file"))
            if role == "significance" and needed in s["nodes"]:
                permitted.add(s["nodes"][needed]["file"])
            for rnd in list(s["rounds"].values()) + [s["active"]]:
                forbidden.update(
                    step["file"]
                    for label, step in (rnd or {}).get("steps", {}).items()
                    if label.endswith(".draft") and step["file"] not in permitted
                )
        blocked = {files[p] for p in forbidden}
        blocked.update(digest(root / name) for name in (VIEW, JOURNAL))
        require(not blocked.intersection(hashes.values()), "必要输入与禁用内容冲突")
    # Parallel peer reports can add exclusions without changing the evidence read.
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
        j, s, files = load(root)
        view = root / VIEW
        require(not view.is_symlink(), "STATE.md 不可为符号链接")
        issues = inspect(root, files)
        if not (view.is_file() and view.read_text(encoding="utf-8") == render(j, s)):
            issues.append("STATE.md 缺失或与日志不一致，核对日志后使用 sync")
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


def manifests(state, action, files):
    from workflow import _closure_deps

    node = state["nodes"][action["id"]]
    pre = node["preflight"]
    require(
        Path(node["pdf"]).parent == Path(node["source"]).parent
        or not state["venue"]["policy"].get("source_bundle"),
        "提交源码时主文件与 PDF 须同目录",
    )
    public = {node["pdf"]}
    if state["venue"]["policy"].get("source_bundle"):
        source_dir = Path(node["source"]).parent
        for path in pre["checked"]:
            if path != node["pdf"] and path.lower().endswith(
                (".tex", ".bib", ".png", ".jpg", ".jpeg", ".pdf", ".cls", ".sty", ".bst")
            ):
                require(Path(path).name.casefold() != "paper.pdf", "附件与匿名稿同名")
                require(Path(path).is_relative_to(source_dir), "源码依赖超出稿件目录")
                public.add(path)
    names = [archive_name("anonymous", p, node["pdf"]) for p in public]
    require(len({p.casefold() for p in names}) == len(public), "匿名文件名冲突")
    internal = set(pre["checked"]) | {pre["mapping"], pre["visual"]["file"]}
    if pre.get("edits"):
        internal.add(pre["edits"])
    if pre.get("policy_check"):
        internal.add(pre["policy_check"]["file"])
    if pre.get("title_page"):
        internal.add(pre["title_page"])
    internal.update(action[k] for k in ("disclosure", "policy_review", "summary", "responses"))
    internal.update(r["report"]["file"] for r in node["reviews"].values())
    internal.update([state["venue"]["report"]["file"], state["approval"]["report"]["file"]])
    internal.update(state["venue"][k] for k in ("template", "file", "candidates"))
    for update in state["venue"].get("extensions", []):
        internal.update([update["source"], update["report"]["file"]])
    internal.update(state["outline"][k] for k in ("file", "analysis", "notation"))
    for dep in _closure_deps(state, node["deps"]):
        item = state["nodes"][dep]
        internal.add(item["file"])
        if dep in state.get("significance", {}):
            internal.add(state["significance"][dep]["report"]["file"])
        for k in ("verification", "reproduction", "novelty"):
            if k in item:
                internal.add(item[k]["file"])
        if dep.startswith("X"):
            exp = item.get("experiment")
            require(exp, f"{dep} 缺少可复跑实验")
            internal.update(item["raw"])
            internal.update(exp[k] for k in ("script", "input", "output"))
    return {
        kind: {p: files[p] for p in sorted(paths)}
        for kind, paths in (("anonymous", public), ("internal", internal | public))
    }


def package(base, name, output, approved=()):
    root = project(base, name)
    with locked(root, False):
        journal, state, files = load(root)
        require(
            (root / VIEW).is_file()
            and not (root / VIEW).is_symlink()
            and (root / VIEW).read_text() == render(journal, state),
            "检查点视图不一致",
        )
        require(
            not inspect(root, files) and state["phase"] == "ready" and "packages" in state["final"],
            "尚未通过新版终审",
        )
        from workflow import _closure_deps, venue_policy, policy_current

        venue_policy(state["venue"]["policy"], stamp())
        if state["venue"]["policy"]["kind"] != "internal":
            require(policy_current(state, stamp()), "交付跨日，须重新复核政策")
        experiments = {
            k: state["nodes"][k]["experiment"]
            for k in _closure_deps(state, [state["manuscript"]])
            if k.startswith("X")
        }
        review = publication.preflight(root, state, state["nodes"][state["manuscript"]]["preflight"])
        require(
            review["ok"] and set(review["checked_files"]) <= set(state["final"]["packages"]["internal"]),
            "归档前发现预检失败或未冻结输入",
        )
        require(
            all(files[e["script"]] in approved for e in experiments.values()),
            "归档复跑需逐项授权脚本摘要",
        )
        require(not output.exists() and not output.is_symlink(), "输出目录已存在")
        output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=output.parent) as stage:
            pending = Path(stage) / "pending"
            pending.mkdir()
            result = build_archives(root, state, files, experiments, pending)
            if result["ok"]:
                expected = state["final"].get("archive_check", {}).get("sha256")
                require(not expected or result["sha256"] == expected, "导出内容与终审摘要不符")
                pending.rename(output)
                result["output"] = str(output)
            return result


def archive_name(kind, rel, main):
    if kind == "internal":
        return rel
    return "paper.pdf" if rel == main else Path(rel).relative_to(Path(main).parent).as_posix()


def build_archives(root, state, files, experiments, output):
    import zipfile

    reruns = []
    # Re-export the audited inputs even after a runtime upgrade or a new rerun.
    snapshot = state["final"].get("archive_check", {}).get("snapshot")
    if snapshot is None:
        snapshot = dict(
            runtime=dict(
                python=sys.version.split()[0],
                platform=sys.platform,
                command="python -I experiment.py SEED < INPUT",
            ),
            reruns={k: state["reruns"][k] for k in experiments if k in state.get("reruns", {})},
        )
    main = state["nodes"][state["manuscript"]]["pdf"]
    for kind, manifest in state["final"]["packages"].items():
        path = output / (kind + ".zip")
        with zipfile.ZipFile(path, "x") as archive:
            if kind == "internal":
                require("delivery.json" not in manifest, "保留归档文件名 delivery.json")
                archive.writestr(
                    zipfile.ZipInfo("delivery.json"),
                    encode(
                        dict(
                            files=manifest,
                            experiments=experiments,
                            manuscript=state["manuscript"],
                            venue_version=state["venue"]["version"],
                            runtime=snapshot["runtime"],
                            evidence_graph={
                                k: dict(file=n.get("file"), deps=n["deps"])
                                for k, n in state["nodes"].items()
                                if n.get("file") in manifest
                            },
                            assertions=[
                                v
                                for v in state.get("assertions", {}).values()
                                if v["claim"] in state["writing"]["claims"]
                            ],
                            reruns=snapshot["reruns"],
                            diagnostics=state["nodes"][state["manuscript"]]["preflight"].get(
                                "diagnostics"
                            ),
                            assessment=state["final"]["assessment"],
                            ai_record=state["final"].get("ai_record"),
                            policy=state["venue"]["policy"],
                            profile=state["venue"].get("profile"),
                            extensions=state["venue"].get("extensions", []),
                            changes=state.get("policy_changes", {}).get(state["venue"]["version"]),
                            outline=state["outline"],
                            claims=state["writing"]["claims"],
                            eligibility=state["final"]["eligibility"],
                            human_review="pending",
                        )
                    ),
                )
            for rel, expected in manifest.items():
                data = (root / rel).read_bytes()
                require(hashlib.sha256(data).hexdigest() == expected, "文件已改变")
                require(
                    not re.search(rb"-----BEGIN (?:[A-Z ]+ )?PRIVATE KEY-----", data),
                    "归档检测到私钥，拒绝交付",
                )
                archive.writestr(zipfile.ZipInfo(archive_name(kind, rel, main)), data)
        with zipfile.ZipFile(path) as archive, tempfile.TemporaryDirectory() as folder:
            archive.extractall(folder)
            for rel, expected in manifest.items():
                p = archive_name(kind, rel, main)
                require(digest(Path(folder) / p) == expected, "解压摘要错误")
            if kind == "internal":
                for key, exp in experiments.items():
                    reruns.append(run_experiment(Path(folder), files, key, exp, files[exp["script"]]))
    return dict(
        ok=all(r["ok"] for r in reruns),
        reruns=reruns,
        eligibility=state["final"]["eligibility"],
        snapshot=snapshot,
        sha256={kind: digest(output / (kind + ".zip")) for kind in ("internal", "anonymous")},
    )


def verify_bundle(folder, expected, approved=()):
    """Validate two exported ZIPs against an independent receipt, without the project."""
    import zipfile

    fields(expected, "anonymous internal")
    reruns = []
    for kind in ("anonymous", "internal"):
        path = folder / (kind + ".zip")
        require(
            path.is_file() and not path.is_symlink() and digest(path) == expected[kind],
            f"{kind} 与独立终审摘要不符",
        )
        with zipfile.ZipFile(path) as archive, tempfile.TemporaryDirectory() as tmp:
            names = archive.namelist()
            require(
                len(names) == len(set(names))
                and all(
                    Path(n).as_posix() == n
                    and not Path(n).is_absolute()
                    and all(not part.startswith(".") for part in Path(n).parts)
                    and "\\" not in n
                    for n in names
                ),
                "非法或重复归档路径",
            )
            require(archive.testzip() is None, "归档损坏")
            root = Path(tmp).resolve()
            archive.extractall(root)
            if kind == "anonymous":
                require("paper.pdf" in names and "delivery.json" not in names, "匿名包结构错误")
                evidence(root, "paper.pdf")
                continue
            delivery = parse((root / "delivery.json").read_text())
            files = delivery["files"]
            require(set(names) == set(files) | {"delivery.json"}, "内部包文件缺失或多余")
            for name, sha in files.items():
                require(evidence(root, name) == sha, "归档证据不符")
            for cid in delivery["claims"]:
                require(cid in delivery["evidence_graph"], "缺主张证据")
            for key, exp in delivery["experiments"].items():
                require(all(exp[k] in files for k in ("script", "input", "output")), "缺实验输入")
                sha = files[exp["script"]]
                require(sha in approved, "复跑须独立授权脚本摘要")
                reruns.append(run_experiment(root, files, key, exp, sha))
    return dict(ok=all(r["ok"] for r in reruns), reruns=reruns, sha256=expected)


def reproduce(base, name, key, approved, restricted=False):
    root = project(base, name)
    with locked(root, False):
        _, state, files = load(root)
        node = state["nodes"][key]
        require(
            key.startswith("X") and not node.get("withdrawn") and not inspect(root, files),
            "实验或证据失效",
        )
        return run_experiment(root, files, key, node["experiment"], approved, restricted)


def run_experiment(root, files, key, exp, approved, restricted=False):
    import subprocess

    with tempfile.TemporaryDirectory() as folder:
        script = Path(folder) / "experiment.py"
        shutil.copyfile(root / exp["script"], script)
        require(digest(script) == approved == files[exp["script"]], "未授权此脚本摘要")
        data = (root / exp["input"]).read_bytes()
        require(hashlib.sha256(data).hexdigest() == files[exp["input"]], "实验输入变化")
        from isolation import restricted_python

        command = restricted_python(script, root) if restricted else [sys.executable, "-I", str(script)]
        try:
            result = subprocess.run(
                command + [exp["seed"]], input=data, cwd=folder, env={}, capture_output=True, timeout=30
            )
        except subprocess.TimeoutExpired as exc:
            raise ValueError("复跑超时") from exc
        actual = hashlib.sha256(result.stdout).hexdigest()
        expected = files[exp["output"]]
        comparison = compare_output(result.stdout, (root / exp["output"]).read_bytes(), exp["tolerance"])
        return dict(
            ok=result.returncode == 0 and comparison["match"],
            comparison=comparison,
            exit_code=result.returncode,
            actual=actual,
            expected=expected,
            id=key,
        )


def library_impact(base, name, entry, version):
    from workflow import repair_scope

    root = project(base, name)
    target = next((v for v in entry["versions"] if v["version"] == version), None)
    require(target, "未登记新版")
    old = {v["sha256"] for v in entry["versions"]} - {target["sha256"]}
    with locked(root, False):
        _, state, files = load(root)
        require(not inspect(root, files), "证据异常")
        sources = sorted(
            k
            for k, n in state["nodes"].items()
            if k.startswith("S") and not n.get("withdrawn") and files[n["file"]] in old
        )
        return dict(
            version=version,
            missing=not target["available"],
            sources=sources,
            **{key: value for key, value in repair_scope(state, sources).items() if key != "retained"},
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("runs"), help="研究项目父目录")
    sub = parser.add_subparsers(dest="cmd", required=True)
    import library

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
    for cmd in (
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
    ):
        p = sub.add_parser(cmd)
        if (
            cmd
            not in (
                "list",
                "formal",
                "references",
                "doctor",
                "library-show",
                "library-cache",
                "verify-bundle",
            )
            and cmd not in validators
        ):
            p.add_argument("name")
        if cmd == "repair-scope":
            p.add_argument("--id", action="append", required=True)
        if cmd == "library-impact":
            p.add_argument("--also", action="append", default=[])
        if cmd in ("library-show", "library-cache", "library-impact"):
            p.add_argument("--alias", required=True)
            if cmd != "library-show":
                p.add_argument("--version", required=True)
            if cmd == "library-cache":
                p.add_argument("--source", type=Path, required=True)
                p.add_argument("--licensed", action="store_true")
        if cmd == "verify-bundle":
            p.add_argument("--folder", type=Path, required=True)
            p.add_argument("--internal", required=True)
            p.add_argument("--anonymous", required=True)
            p.add_argument("--approve-sha256", action="append", default=[])
        if cmd == "doctor":
            p.add_argument(
                "--formal", action="append", choices=["lean", "easycrypt", "tamarin-prover"], default=[]
            )
            p.add_argument("--cache", type=Path)
            p.add_argument("--require-references", action="store_true")
        if cmd == "package":
            p.add_argument("--output", type=Path, required=True)
            p.add_argument("--approve-sha256", action="append", default=[])
        if cmd in ("audit-structure", "preflight-manuscript"):
            p.add_argument("--source", required=True)
            if cmd == "preflight-manuscript":
                for option in ("pdf", "log", "mapping"):
                    p.add_argument("--" + option, required=True)
                p.add_argument("--forbidden-term", action="append", default=[])
        if cmd == "reproduce":
            p.add_argument("--restrict-project", action="store_true")
            p.add_argument("--id", required=True)
            p.add_argument("--approve-sha256", required=True)
        if cmd == "init":
            p.add_argument(
                "--no-default-references", action="store_true", help="不检查当前目录下的 references/"
            )
        if cmd in ("apply", "sync"):
            p.add_argument("--at", type=int, required=True, help="预期检查点编号")
        if cmd == "apply" or cmd in validators:
            p.add_argument("--input", type=Path, help="默认由标准输入接收 JSON")
        if cmd == "apply":
            p.add_argument("--approve-sha256", action="append", default=[])
            p.add_argument(
                "--reference", action="append", default=[], help="scope 指定参考文件或目录，可重复"
            )
            p.add_argument("--plan", action="store_true", help="成功后只返回同一版本的调度计划和证据数")
        if cmd == "pack":
            p.add_argument("--premise", action="append", default=[])
            p.add_argument("--output", type=Path)
            p.add_argument("--role", required=True, choices=sorted(ROLE_PROMPTS))
            p.add_argument("--round", dest="round_id")
            p.add_argument("--route")
            p.add_argument("--target")
            p.add_argument("--referee-role")
        if cmd == "formal":
            p.add_argument("--project", dest="project_name")
            p.add_argument("--file", dest="files", action="append", required=True)
        if cmd == "audit-manuscript":
            p.add_argument("--id", dest="manuscript_id")
            p.add_argument("--bib", action="append", default=[])
            p.add_argument("--log", dest="log_path")
            p.add_argument("--claims-map", dest="claims_map_path")
            p.add_argument("--forbidden-term", action="append", default=[])
    args = parser.parse_args()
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
        return dict(
            ok=True,
            rev=status["rev"],
            reported_usage=usage or None,
            quality=dict(
                manuscripts=len(reports),
                withdrawn=sum("withdrawn" in m for m in reports),
                reviews=sum(len(m["reviews"]) for m in reports),
                unresolved_current=[
                    role
                    for role, rev in state["nodes"]
                    .get(state["manuscript"], {})
                    .get("reviews", {})
                    .items()
                    if not rev["cleared"]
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
        from workflow import repair_scope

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
            return publication.structure(
                root, args.source, state["venue"]["policy"], outline=state.get("outline")
            )
        return publication.preflight(root, state, vars(args), args.forbidden_term)
    if cmd == "reproduce":
        return reproduce(base, args.name, args.id, args.approve_sha256, args.restrict_project)
    if cmd == "list":
        require(not base.is_symlink(), "不可使用链接目录")
        return {
            "projects": sorted(
                p.name
                for p in base.glob("*")
                if p.is_dir() and not p.is_symlink() and (p / JOURNAL).is_file()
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
