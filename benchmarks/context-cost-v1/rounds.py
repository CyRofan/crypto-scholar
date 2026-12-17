"""Replay synthetic role dispatch from selection to audit, using temporary test fixtures."""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
from test_harness import FINAL, REFEREES, Project, harness, report, step


def simulate(fixed, failure=False):
    project = Project()
    project.setUp()
    counts = Counter()
    inputs = []

    def dispatch(lemma=None, manual=None):
        plan = harness.plan(project.base, project.name)
        tasks = [dict(role="lemma", target=lemma)] if lemma else list(plan["tasks"])
        if manual:
            tasks = [manual]
        roles = {t["role"] for t in tasks}
        # Control policy always runs the summarizer and settlement advisor.
        if not lemma and fixed and plan["stage"] == "plan_next_round" and "summarizer" not in roles:
            tasks.append(dict(role="summarizer", route="A"))
        if not lemma and fixed and plan["stage"] == "round_settle" and "advisor" not in roles:
            tasks.append(dict(role="advisor"))
        for task in tasks:
            role = task["role"]
            if role in ("coordinator", "static_audit"):
                continue
            packet = harness.pack(
                project.base,
                project.name,
                role,
                route=task.get("route"),
                round_id=task.get("round"),
                referee_role=task.get("referee_role"),
                target=task.get("target"),
            )
            counts[role] += 1
            inputs.append((ROOT / packet["prompt"]).read_text(encoding="utf-8") + harness.encode(packet))
        return plan["stage"]

    try:
        project.select()
        for i in range(1, 4):
            dispatch()
            begin = dict(op="begin", routes={"A": f"C0{i}@1"})
            if fixed or i > 1:
                begin["briefs"] = {"A": f"brief-{i}.md"}
                project.put(begin["briefs"]["A"])
            project.commit(begin)
            dispatch()
            project.commit(step("A.draft", i))
            dispatch()
            proof = step("A.proof", i)
            proof["pass"] = not (failure and i == 1)
            project.commit(proof, step("A.adversary", i))
            dispatch()
            project.commit(step("cross", i))
            dispatch()
            project.commit(dict(op="close", file=f"summary-{i}.md", progress=proof["pass"]))
            if i < 3 and proof["pass"]:
                project.put(f"lemma-{i}.md")
                dispatch(f"lemma-{i}.md")
                project.commit(
                    dict(
                        op="register",
                        id=f"L0{i}@1",
                        file=f"lemma-{i}.md",
                        deps=["S01@1"],
                        author=f"r{i}-A.draft",
                        verification=report(f"independent-{i}"),
                    )
                )
        claim = project.claim()
        claim.update(id="C03@1", deps=["L02@1"], round="R003", file="r3-A.draft.md")
        claim["novelty"]["claim"] = claim["id"]
        project.commit(claim)
        dispatch()
        project.commit(
            dict(op="significance", target=claim["id"], report=report("value"), confidence="medium")
        )
        dispatch()
        policy = dict(
            kind="internal",
            identity="test",
            track="report",
            stage="draft",
            deadline="rolling",
            rules=dict(fallback="no venue"),
            pages=12,
            sections=[],
            anonymous=True,
            **{"class": "article"},
        )
        project.put("venue.md")
        dispatch(manual=dict(role="policy", target="venue.md"))
        project.commit(
            dict(
                op="venue_lock",
                version="v1",
                policy=policy,
                file="venue.md",
                claims=[claim["id"]],
                template="template.md",
                candidates="options.md",
                author="analyst",
                report=report("policy"),
            )
        )
        dispatch(manual=dict(role="style"))
        dispatch()
        project.commit(
            dict(
                op="outline",
                version="o1",
                venue="v1",
                author="designer",
                file="outline.md",
                analysis="style.md",
                notation="notation.md",
                sections=[
                    dict(
                        title="Introduction",
                        pages=2,
                        claims=[claim["id"]],
                        required=True,
                        rules=["fallback"],
                    )
                ],
            )
        )
        dispatch()
        project.commit(
            dict(op="outline_review", version="o1", approved=True, report=report("reader")),
            dict(
                op="write",
                claims=[claim["id"]],
                file="venue.md",
                target="test",
                venue="v1",
                outline="o1",
            ),
        )
        for i in (1, 2):
            dispatch()
            project.put(f"v{i}.tex")
            dispatch(manual=dict(role="editor", target=f"v{i}.tex"))
            project.manuscript(i)
            dispatch()
            for role in REFEREES:
                project.commit(
                    dict(
                        op="review",
                        id=f"M01@{i}",
                        role=role,
                        report=report(f"{role}-{i}"),
                        cleared=i == 2 or role != "fit",
                    )
                )
            if i == 1:
                project.commit(dict(op="revise", reason="layout"))
        dispatch()
        project.commit(
            dict(op="finish", id="M01@2", checks=dict.fromkeys(FINAL, True), report=report("audit"))
        )
        if dispatch() != "ready_for_human" or not project.read("verify")["ok"]:
            raise RuntimeError("synthetic replay failed")
        return counts, inputs
    finally:
        project.doCleanups()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--encoding", help="optional tiktoken encoding (may download vocabulary)")
    args = parser.parse_args()
    if args.encoding:
        import tiktoken

        encode = tiktoken.get_encoding(args.encoding).encode_ordinary
    for failure in (False, True):
        old, new = [simulate(fixed, failure) for fixed in (True, False)]
        for role in (
            "researcher",
            "proof",
            "adversary",
            "cross",
            "ledger",
            "novelty",
            "lemma",
            "significance",
            "venue",
            "policy",
            "style",
            "editor",
            "outline",
            "outline_review",
            "writer",
            "referee",
            "auditor",
        ):
            if not old[0][role] or old[0][role] != new[0][role]:
                raise RuntimeError(role)
        for policy, (counts, inputs) in zip(("fixed", "conditional"), (old, new)):
            row = dict(
                policy=policy,
                failure=failure,
                calls=len(inputs),
                roles=counts,
                characters=sum(map(len, inputs)),
            )
            if args.encoding:
                row.update(encoding=args.encoding, tokens=sum(len(encode(s)) for s in inputs))
            print(json.dumps(row))
