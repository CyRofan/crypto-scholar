"""Project journal persistence, locking, integrity checks, compact STATE.md rendering, and reference snapshots."""

import hashlib
import json
import os
import re
import shutil
import tempfile
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime
from pathlib import Path

from checks import digest, evidence, fields, require, unique
from engine import (
    CURRENT_CONTRACT,
    PHASE,
    apply,
    effective_reviews,
    expected_steps,
    initial,
    unresolved,
)

JOURNAL = ".harness.json"
VIEW = "STATE.md"
FORMAT = 1
SUPPORTED_CONTRACTS = tuple(range(1, 12))
REFERENCE_TYPES = {".pdf", ".md", ".txt", ".tex", ".bib", ".docx", ".html", ".htm", ".epub", ".rtf"}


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
        require(type(version) is int and version in SUPPORTED_CONTRACTS, "无法识别研究日志版本")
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


def load_checked(root):
    """Load journal and verify both evidence files and STATE.md view consistency (deduplicated helper)."""
    j, s, files = load(root)
    view = root / VIEW
    require(not view.is_symlink(), "STATE.md 不可为符号链接")
    issues = inspect(root, files)
    matches = view.is_file() and view.read_text(encoding="utf-8") == render(j, s)
    if not matches:
        issues.append("STATE.md 缺失或与日志不一致，核对日志后使用 sync")
    return j, s, files, issues, matches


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
        todo = [label for label in expected_steps(r, contract=CURRENT_CONTRACT) if label not in r["steps"]]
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


def _compact_active_summary(s):
    """Render concise, token-efficient lines for active round / writing / manuscript instead of raw JSON."""
    lines = []
    if s["active"]:
        r = s["active"]
        done = ", ".join(sorted(r["steps"])) or "无"
        lines.append(
            f"- 活跃轮次　{r['id']} · 路线 {', '.join(f'{k}={v}' for k, v in sorted(r['routes'].items()))} · 已完成 {done}"
        )
    if s["pause"]:
        lines.append(f"- 暂停原因　{s['pause']['reason']}（原阶段 {PHASE[s['pause']['previous']]}）")
    if s["writing"]:
        w = s["writing"]
        lines.append(f"- 写作锁定　目标 {w['target']} · 主张 {', '.join(w['claims'])}")
    if s["manuscript"]:
        lines.append(f"- 当前稿件　{s['manuscript']}")
    if s["final"]:
        lines.append(f"- 终审状态　{s['final'].get('eligibility', 'ready')} · 人工核查 {s['final'].get('human_review', 'pending')}")
    return lines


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
    if s.get("failure_ledger"):
        top_modes = ", ".join(
            f"{k}×{v}" for k, v in sorted(s["failure_ledger"].items(), key=lambda kv: (-kv[1], kv[0]))[:8]
        )
        lines.extend(["", f"## 高频失败模式　{top_modes}"])
    lines.extend(["", "## 活跃工作与证据", ""])
    lines.extend(_compact_active_summary(s))
    for key, value in s["nodes"].items():
        status = f"暂停引用({value['withdrawn']['source']})" if value.get("withdrawn") else "已登记"
        meta = []
        if value.get("crypto_contract"):
            cc = value["crypto_contract"]
            meta.append(f"{cc['model']}/{cc['bound_type']}")
        if value.get("summary"):
            meta.append(value["summary"])
        suffix = (" · " + " · ".join(meta)) if meta else ""
        lines.append(
            f"- {key}　{status} · 依赖 {', '.join(value['deps']) or '无'} · "
            f"{value.get('file') or value.get('pdf')}{suffix}"
        )
        eff = effective_reviews(value) if key.startswith("M") else {}
        if eff:
            rev_str = ", ".join(
                f"{r}={'✓' if v['cleared'] else '✗'}{'(继承)' if v.get('carried_from') else ''}"
                for r, v in sorted(eff.items())
            )
            lines.append(f"  - 审稿　{rev_str}")
    lines.extend(["", "## 最近事件", ""])
    for event in j["events"][-5:]:
        lines.append(
            f"- #{event['rev']}　{event['action']['op']}　"
            f"{event['action'].get('reason', '')}　{', '.join(event['files'])}"
        )
    return "\n".join(lines) + "\n"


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


def reference_actions(root, state, files, action, paths, preview=None):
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
    if preview is not None:
        for _, dest, fingerprint in copies:
            if dest.exists() or dest.is_symlink():
                require(not dest.is_symlink() and dest.is_file() and digest(dest) == fingerprint,
                        "文献副本与原文不一致")
            preview[dest.relative_to(root).as_posix()] = fingerprint
        return events + [dict(action, references=refs)], skipped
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
