"""Optional, local index for public bibliographic records."""

import json
import re
import sqlite3
from contextlib import closing
from checks import fields, require, string, strings


def canonical(identifier):
    key = identifier.strip().lower()
    key = re.sub(r"^https?://(?:dx\.)?doi.org/|^doi:\s*", "", key)
    key = re.sub(r"^https?://arxiv.org/abs/", "arxiv:", key)
    key = re.sub(r"^https?://eprint.iacr.org/", "eprint:", key)
    return string(key, "alias")


def index(root, record):
    fields(
        record,
        "aliases version public url accessed locations sha256 available",
        "citations errata anchors",
    )
    require(record["public"] is True and type(record["available"]) is bool, "仅收录公开文献元数据")
    aliases = sorted({canonical(k) for k in strings(record["aliases"], "aliases", 1, 32)})
    for key in ("version", "url", "accessed"):
        string(record[key], key)
    strings(record["locations"], "locations")
    for anchor in record.get("anchors", []):
        fields(anchor, "kind label page locator")
        require(
            anchor["kind"] in ("theorem", "definition", "algorithm", "parameters", "erratum"),
            "定位类型无效",
        )
        for field in ("label", "page", "locator"):
            string(anchor[field], field)
    strings(record.get("citations", []), "citations")
    if "errata" in record:
        strings(record["errata"], "errata")
    require(not root.is_symlink() and not (root / "index.sqlite").is_symlink(), "索引不可为链接")
    require(re.fullmatch("[0-9a-f]{64}", record["sha256"]), "需要版本摘要")
    root.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(root / "index.sqlite")) as db, db:
        db.executescript("""
          CREATE TABLE IF NOT EXISTS aliases(alias TEXT PRIMARY KEY, work TEXT);
          CREATE TABLE IF NOT EXISTS versions(work TEXT, version TEXT, digest TEXT, data TEXT,
            PRIMARY KEY(work,version));
        """)
        db.execute("BEGIN IMMEDIATE")
        works = {
            row[0]
            for key in aliases
            for row in db.execute("SELECT work FROM aliases WHERE alias=?", (key,))
        }
        require(len(works) <= 1, "别名冲突，需人工消歧")
        work = next(iter(works), aliases[0])
        db.executemany("INSERT OR IGNORE INTO aliases VALUES (?,?)", [(k, work) for k in aliases])
        rows = db.execute("SELECT version,digest,data FROM versions WHERE work=?", (work,)).fetchall()
        previous = {v: d for v, d, _ in rows}
        version = record["version"]
        require(version not in previous or previous[version] == record["sha256"], "同版摘要变化，请升版")
        if version in previous:
            prior = next(json.loads(data) for v, _, data in rows if v == version)
            for field in ("locations", "citations", "anchors", "errata"):
                if field in prior or field in record:
                    merged = list(prior.get(field, []))
                    for value in record.get(field, []):
                        if value not in merged:
                            merged.append(value)
                    record = dict(record, **{field: merged})
            if record["accessed"] < prior["accessed"]:
                record = dict(
                    record, accessed=prior["accessed"], available=prior["available"], url=prior["url"]
                )
            db.execute(
                "UPDATE versions SET data=? WHERE work=? AND version=?",
                (json.dumps(record, ensure_ascii=False), work, version),
            )
        db.execute(
            "INSERT OR IGNORE INTO versions VALUES (?,?,?,?)",
            (work, version, record["sha256"], json.dumps(record, ensure_ascii=False)),
        )
        return dict(
            work=work,
            previous=[json.loads(data) for _, _, data in rows],
            recheck=[v for v, d in previous.items() if d != record["sha256"]],
            missing=not record["available"],
        )


def lookup(root, alias):
    """Resolve citation edges at read time, including aliases added after indexing."""
    path = root / "index.sqlite"
    require(path.is_file() and not path.is_symlink(), "没有本地索引")
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        aliases = dict(db.execute("SELECT alias,work FROM aliases"))
        work = aliases.get(canonical(alias))
        require(work, "未登记此文献")
        versions, cited_by = [], []
        for source, version, data in db.execute(
            "SELECT work,version,data FROM versions ORDER BY work,version"
        ):
            row = json.loads(data)
            targets = sorted({aliases.get(canonical(k), canonical(k)) for k in row.get("citations", [])})
            if source == work:
                versions.append(dict(row, targets=targets))
            if work in targets:
                cited_by.append(dict(work=source, version=version))
        return dict(work=work, versions=versions, cited_by=cited_by)


def cache(root, alias, version, source, licensed):
    from checks import digest

    require(licensed is True, "缓存全文须明确允许本地保存")
    item = next((x for x in lookup(root, alias)["versions"] if x["version"] == version), None)
    require(item and item["available"] and item["public"], "无可缓存的公开版本")
    require(source.is_file() and not source.is_symlink(), "缺少普通文件")
    data = source.read_bytes()
    import hashlib

    sha = item["sha256"]
    require(hashlib.sha256(data).hexdigest() == sha, "全文摘要与索引不符")
    folder = root / "versions"
    require(not folder.is_symlink(), "缓存目录不可为链接")
    folder.mkdir(exist_ok=True)
    dest = folder / sha
    if dest.exists():
        require(not dest.is_symlink() and digest(dest) == sha, "缓存损坏，拒绝覆盖")
    else:
        with dest.open("xb") as stream:
            stream.write(data)
    return dict(ok=True, sha256=sha, version=version)
