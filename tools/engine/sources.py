"""Compute source review obligations from live claim dependencies."""
from .state import _closure_deps


def affected_claims(state, *sources):
    targets = set(sources)
    return sorted(k for k, node in state["nodes"].items()
                  if k.startswith("C") and not node.get("withdrawn")
                  and targets.intersection(_closure_deps(state, [k])))


def linked_sources(state):
    """Also recognize the exact version/path convention of contract 5 library-attach."""
    nodes = state["nodes"]
    for key, node in nodes.items():
        if not key.startswith("S") or node.get("withdrawn"):
            continue
        previous = node.get("previous")
        if not previous and node.get("access_level") == "full_pdf" and node.get("file") == f"sources/{key}.pdf":
            stem, version = key.split("@")
            candidate = f"{stem}@{int(version)-1}"
            old = nodes.get(candidate, {})
            if old.get("access_level") == "abstract_only" and old["location"] == node["location"]:
                previous = candidate
        if previous:
            yield previous, key


def obligations(state):
    nodes = state["nodes"]
    attached = dict(linked_sources(state))
    for key, node in sorted(nodes.items()):
        if not key.startswith("S") or node.get("access_level") != "abstract_only":
            continue
        source = attached.get(key)
        if not source and node.get("withdrawn"):
            continue
        affected = affected_claims(state, key, source)
        review = state.get("source_reviews", {}).get(source)
        stage = "fulltext_attached" if source else "abstract_only"
        if review:
            stage = "fulltext_reviewed"
            if review["impact"] == "no_change":
                if set(affected) <= set(review["affected_claims"]):
                    stage = "impact_resolved"
        yield dict(id=key, source=source, location=node["location"], stage=stage,
                   affected_claims=affected, impact=review["impact"] if review else None)


def blockers(state, claims):
    return [f'{row["id"]} 待独立补读或处理影响 ({row["stage"]})'
            for row in obligations(state) if row["stage"] != "impact_resolved"
            and set(row["affected_claims"]).intersection(claims)]
