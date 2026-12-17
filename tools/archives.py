"""Delivery archive manifests, reproducible experiment reruns, bundle verification, and library impact."""

import hashlib
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import publication
from checks import compare_output, digest, evidence, fields, require, venue_policy
from engine import _closure_deps, effective_reviews, policy_current, repair_scope
from isolation import restricted_python
from storage import encode, inspect, load, load_checked, locked, parse, project, stamp


def archive_name(kind, rel, main):
    if kind == "internal":
        return rel
    return "paper.pdf" if rel == main else Path(rel).relative_to(Path(main).parent).as_posix()


def manifests(state, action, files):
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
    internal.update(r["report"]["file"] for r in effective_reviews(node).values())
    internal.update([state["venue"]["report"]["file"], state["approval"]["report"]["file"]])
    internal.update(state["venue"][k] for k in ("template", "file", "candidates"))
    for update in state["venue"].get("extensions", []):
        internal.update([update["source"], update["report"]["file"]])
    for k in ("file", "analysis", "notation"):
        if state["outline"].get(k):
            internal.add(state["outline"][k])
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


def run_experiment(root, files, key, exp, approved, restricted=False):
    with tempfile.TemporaryDirectory() as folder:
        script = Path(folder) / "experiment.py"
        shutil.copyfile(root / exp["script"], script)
        require(digest(script) == approved == files[exp["script"]], "未授权此脚本摘要")
        data = (root / exp["input"]).read_bytes()
        require(hashlib.sha256(data).hexdigest() == files[exp["input"]], "实验输入变化")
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


def build_archives(root, state, files, experiments, output):
    reruns = []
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
                            diagnostics=state["nodes"][state["manuscript"]]["preflight"].get("diagnostics"),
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


def package(base, name, output, approved=()):
    root = project(base, name)
    with locked(root, False):
        _, state, files, issues, matches = load_checked(root)
        require(matches, "检查点视图不一致")
        require(
            not issues and state["phase"] == "ready" and "packages" in state["final"],
            "尚未通过新版终审",
        )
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


def verify_bundle(folder, expected, approved=()):
    """Validate two exported ZIPs against an independent receipt, without the project."""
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


def library_impact(base, name, entry, version):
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
