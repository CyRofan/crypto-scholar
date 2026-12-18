"""Read-only edition and template metadata. Historical rules never certify an open CFP."""
import json
import re
from pathlib import Path

from .core import evidence, require, unique
from .venue_scoring import ROOT, catalog

TEMPLATE_RELEASE = "2026-12-18"


def read(path):
    return json.loads(path.read_text(encoding="utf8"), object_pairs_hook=unique)


def show(name, edition=None):
    profile = catalog().get(name)
    require(profile, "未知投稿目标")
    folder = ROOT / profile["slug"] / "policies"
    snapshots = [read(p) for p in sorted(folder.glob("*.json")) if not edition or p.stem == edition]
    require(all(item["venue"] == name for item in snapshots), "历史政策与目录目标不符")
    require(not edition or snapshots, "未收录该届官方政策")
    templates = read(ROOT / "templates" / (TEMPLATE_RELEASE + ".json"))
    template = templates.get(profile["slug"], templates.get(profile["template"]))
    return dict(ok=True, venue=name, planning=profile, policies=snapshots, template=template,
                release=TEMPLATE_RELEASE, scope="起草参考。历史投稿要求与模板发布版本分别核对，不代表当前开放。")


def venue_check(venue, now):
    from .novelty_venue import venue_policy, submission_profile
    policy = venue["policy"]
    venue_policy(policy, now)
    external = policy["kind"] not in ("target_draft", "internal")
    if external:
        submission_profile(policy, venue.get("profile"), now)
    profile = venue.get("profile") or {}
    return dict(ok=True, venue=policy["identity"], kind=policy["kind"], deadline=policy["deadline"],
                pages=policy["pages"], page_scope=policy.get("page_scope", "all"),
                pending=policy["rules"].get("pending", profile.get("human_pending", [])),
                scope="仅复核锁定快照，未联网核验开放状态",
                eligibility="pending-human-review" if external else "draft-only")


def template_check(root, source, venue, tex, cache=None):
    policy = venue["policy"]
    warnings, checked = [], []
    profile = venue.get("profile") or {}
    ref = show(policy["identity"]) if policy["identity"] in catalog() and policy["kind"] == "target_draft" else {}
    template = ref.get("template") or {}
    approved = profile.get("template_files") or template.get("files", {})
    required = ref.get("planning", {}).get("package")

    def scan():
        return _scan(tex, policy, template, required, profile, approved)

    issues = cache.get("template", [tex, policy, template, required, profile, approved], scan) if cache else scan()
    if not approved and policy["kind"] != "internal":
        warnings.append("未锁定可核验模板摘要")
    for name, sha in approved.items():
        path = (Path(source).parent / name).as_posix()
        if not (root / path).is_file():
            if profile:
                issues.append(f"缺少锁定文件 {name}")
            elif not name.endswith(".bst") or r"\bibliographystyle" in tex:
                warnings.append(f"缺本地文件 {name}，无法核实系统模板版本")
            continue
        if evidence(root, path) != sha:
            issues.append(f"模板摘要不匹配 {name}")
        checked.append(path)
    return dict(ok=not issues, issues=issues, warnings=warnings, files=checked,
                template_release=ref.get("release"), scope="静态源码与本地文件检查，页数和 PDF 元数据由 preflight-manuscript 检查")


def _scan(tex, policy, template, required, profile, approved):
    issues = []
    classes = re.findall(r"\\documentclass\s*(?:\[([^]]*)\])?\s*\{([^{}]+)\}", tex)
    if len(classes) != 1 or classes[0][1] != policy["class"]:
        issues.append("文档类必须唯一且与锁定目标一致")
    else:
        options = [v.strip() for v in classes[0][0].split(",") if v.strip()]
        expected = policy.get("options")
        if expected is not None and sorted(options) != sorted(expected):
            issues.append("文档类选项与锁定要求不符")
        if policy["class"] == "llncs" and any(x not in ("runningheads", "envcountsame", "envcountsect",
                "oribibl", "orivec", "openbib", "deutsch", "francais") for x in options) and expected is None:
            issues.append("存在未核准的 LNCS 类选项")
    packages = {name.strip() for names in re.findall(r"\\usepackage\s*(?:\[[^]]*\])?\s*\{([^{}]+)\}", tex)
                for name in names.split(",")}
    if required and required not in packages:
        issues.append(f"缺少目标样式包 {required}")
    if policy["kind"] != "internal":
        if packages.intersection({"geometry", "fullpage", "savetrees", "anysize", "typearea"}) or re.search(
            r"\\(?:newgeometry|geometry|linespread|fontsize|baselinestretch)\b|(?:\\(?:setlength|addtolength)\s*\{\s*|\\(?:advance|multiply)\s*)\\(?:textwidth|textheight|oddsidemargin|"
            r"evensidemargin|topmargin|hoffset|voffset|columnsep|baselineskip)\b|\\(?:textwidth|textheight|topmargin|baselineskip)\s*=|\\(?:vspace|hspace)\*?\s*\{\s*-", tex
        ):
            issues.append("检测到页边距、字号或间距覆盖，请恢复目标版式")
    styles = re.findall(r"\\bibliographystyle\s*\{([^{}]+)\}", tex)
    expected_style = template.get("bibliography")
    if profile:
        stylesheets = [Path(name).stem for name in approved if name.endswith(".bst")]
        if len(stylesheets) == 1:
            expected_style = stylesheets[0]
    if expected_style and (styles or re.search(r"\\bibliography\s*\{", tex)) and styles != [expected_style]:
        issues.append(f"参考文献样式须为 {expected_style}")
    if template.get("options") and len(classes) == 1 and sorted(options) != sorted(template["options"]):
        issues.append("模板要求的纸张、栏数或字号与源码不一致")
    return issues
