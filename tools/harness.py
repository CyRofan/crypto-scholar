"""Local, model-free project journal and evidence checks for AI agent clients."""

import argparse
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
    digest,
    evidence,
    fields,
    lattice,
    novelty,
    rank,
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
        fields(record, "rev time action files prev")
        require(record["rev"] == index and record["prev"] == tip, f"检查点链断裂 #{index}")
        names = set()
        apply(s, deepcopy(record["action"]), names.add, replay=True)
        require(
            isinstance(record["files"], dict) and set(record["files"]) == names,
            f"证据索引不匹配 #{index}",
        )
        for name, digest in record["files"].items():
            require(files.setdefault(name, digest) == digest, f"证据版本冲突 {name}")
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
    return (not item.name.startswith((".", "~$")) and not item.is_symlink()
            and item.suffix.lower() in REFERENCE_TYPES and item.is_file())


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
    require(isinstance(action, dict) and action.get("op") == "scope",
            "--reference 只适用于单个 scope 事件")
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
        require(path.parts and not path.is_absolute()
                and all(not part.startswith(".") for part in path.parts),
                "请指定工作区内的文献文件或子目录")
        path = Path.cwd() / path
        require(path.resolve(strict=True) == path and root not in path.parents and path != root,
                "参考文献不能使用链接或当前研究项目目录")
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
                events.append(dict(op="register", id=key, deps=[],
                                   file=dest.relative_to(root).as_posix(),
                                   location="用户提供的参考文献 " + item.name))
            if key not in refs:
                refs.append(key)
        require(found, f"未找到可登记的参考文献 {path.name}")
    # All inputs are validated before copying. Never replace a frozen file.
    with tempfile.TemporaryDirectory(dir=sources) as staging:
        for item, dest, fingerprint in copies:
            if dest.exists() or dest.is_symlink():
                require(not dest.is_symlink() and dest.is_file() and digest(dest) == fingerprint,
                        f"文献副本与原文不一致 {item.name}")
                continue
            temp = Path(staging) / dest.name
            require(item.resolve(strict=True) == item, "参考文件路径发生变化")
            with item.open("rb") as src, temp.open("xb") as dst:
                shutil.copyfileobj(src, dst)
            require(digest(temp) == fingerprint, f"导入期间文件发生变化 {item.name}")
        for temp in Path(staging).iterdir():
            os.link(temp, sources / temp.name)
    return events + [dict(action, references=refs)], skipped


def execute(base, name, command, at=None, actions=None, *, with_plan=False, references=()):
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
                for action in actions:
                    names = set()
                    apply(s, deepcopy(action), names.add)
                    sealed = {k: evidence(root, k) for k in sorted(names)}
                    for k, value in sealed.items():
                        require(files.setdefault(k, value) == value, f"已冻结文件变化 {k}")
                    record = {
                        "rev": len(j["events"]) + 1,
                        "time": stamp(),
                        "action": action,
                        "files": sealed,
                        "prev": j["tip"],
                    }
                    j["tip"] = checksum(record)
                    j["events"].append(record)
                require(not inspect(root, files), "写入期间证据发生变化")
                if with_plan:
                    # Compute before committing so a planning error cannot invite a duplicate write.
                    dispatch = build_plan(s)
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
            if references:
                dispatch.update(references=s["scope"]["references"], skipped=skipped)
            dispatch.update(ok=True, rev=result["rev"], evidence=len(files))
            return dispatch
        if command == "status":
            result["state"] = s
        return result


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
        out = build_plan(s)
        out.update(ok=True, rev=len(j["events"]))
        return out


def pack(base, name, role, *, round_id=None, route=None, target=None, referee_role=None):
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
        packet = build_pack(
            s, role, round_id=round_id, route=route, target=target, referee_role=referee_role
        )
        for rel in packet["allowed_files"]:
            evidence(root, rel)
        packet.update(ok=True, rev=len(j["events"]))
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
            required_claims=node.get("deps", []),
            forbidden_terms=forbidden_terms,
        )
        for dep in node.get("deps", []):
            if s["nodes"].get(dep, {}).get("withdrawn"):
                res["issues"].append(f"稿件依赖的主张已撤回: {dep}")
        res["ok"] = not res["issues"]
        res.update(project=s["project"], rev=len(j["events"]), manuscript=mid)
        return res


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("runs"), help="研究项目父目录")
    sub = parser.add_subparsers(dest="cmd", required=True)
    validators = {
        "rank": lambda data: {"topics": rank(data)},
        "novelty": novelty,
        "bound": bound,
        "lattice": lattice,
        "crypto": crypto,
        "screen": screen_routes,
    }
    for cmd in (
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
        if cmd not in ("list", "formal", "references") and cmd not in validators:
            p.add_argument("name")
        if cmd == "init":
            p.add_argument("--no-default-references", action="store_true",
                           help="不检查当前目录下的 references/")
        if cmd in ("apply", "sync"):
            p.add_argument("--at", type=int, required=True, help="预期检查点编号")
        if cmd == "apply" or cmd in validators:
            p.add_argument("--input", type=Path, help="默认由标准输入接收 JSON")
        if cmd == "apply":
            p.add_argument("--reference", action="append", default=[], help="scope 指定参考文件或目录，可重复")
            p.add_argument("--plan", action="store_true", help="成功后只返回同一版本的调度计划和证据数")
        if cmd == "pack":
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
            return validators[cmd](data)
        return execute(
            base, args.name, cmd, args.at, data if isinstance(data, list) else [data],
            with_plan=args.plan, references=args.reference,
        )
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
    except (ValueError, TypeError, OSError, KeyError, RecursionError) as error:
        print(encode({"ok": False, "error": str(error)}), file=sys.stderr)
        sys.exit(2)
