"""Run unlabelled fixtures in a separate interpreter. Score only after it exits."""
import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parent
COUNTS = dict(evidence=10, scope=8, experiments=8, citations=8, revision=8, venue=6, isolation=6, recovery=6)


def evaluate():
    cases, ids = [], []
    for group, count in COUNTS.items():
        rows = json.loads((ROOT/"cases"/(group+".json")).read_text(encoding="utf8"))
        if len(rows) != count or any(set(row) != {"id","input"} for row in rows):
            raise ValueError(group)
        for row in rows:
            ids.append(row["id"])
            cases.append(dict(group=group,input=row["input"]))
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        for path in (ROOT.parent/"tools").rglob("*.py"):
            target = work/path.relative_to(ROOT.parent)
            target.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(path,target)
        for rel in ("docs/cryptography-verification.md", "docs/lattice-cryptography.md",
                    "prompts/verification/proof-verifier.md", "prompts/verification/counterexample-reviewer.md",
                    "venues/catalog-v2.json"):
            (work/rel).parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(ROOT.parent/rel,work/rel)
        shutil.copyfile(ROOT/"worker.py",work/"worker.py")
        shutil.copyfile(ROOT.parent/"tests/fixtures/history/events.json",work/"fixture.json")
        start = perf_counter()
        process = subprocess.run([sys.executable,"-I","-B","worker.py"],cwd=work,
                                 input=json.dumps(cases).encode(),capture_output=True,timeout=90)
        if process.returncode:
            raise RuntimeError(process.stderr.decode(errors="replace"))
        elapsed = round((perf_counter()-start)*1000,3)
        answers = json.loads(process.stdout)
    key = json.loads((ROOT/"answer-keys/v1.json").read_text(encoding="utf8"))
    if (len(set(ids)) != len(ids) or set(ids) != key.keys() or len(answers) != len(ids)
            or not all(type(x) is bool for x in answers+list(key.values()))):
        raise ValueError("invalid labels or results")
    failed, stats = [], {group:Counter() for group in COUNTS}
    for uid, case, decision in zip(ids,cases,answers):
        row = stats[case["group"]]
        expected = key[uid]
        row["positive" if expected else "negative"] += 1
        if expected == decision:
            row["correct"] += 1
        else:
            failed.append(uid)
            row["false_clearance" if decision else "false_alarm"] += 1
    totals = sum(stats.values(), Counter())
    return dict(ok=not failed, total=len(ids), correct=totals["correct"], groups=stats,
                positive=totals["positive"], negative=totals["negative"],
                failed=failed, wall_time_ms=elapsed, decisions=dict(zip(ids,answers)),
                false_clearance=totals["false_clearance"], false_alarm=totals["false_alarm"],
                false_clearance_rate=totals["false_clearance"]/totals["negative"],
                false_alarm_rate=totals["false_alarm"]/totals["positive"],
                trace_accuracy=stats["evidence"]["correct"]/COUNTS["evidence"],
                isolation_violations=stats["isolation"]["false_clearance"],
                recovery_accuracy=stats["recovery"]["correct"]/COUNTS["recovery"],
                reported_tokens=None)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output",type=Path)
    args = parser.parse_args()
    result = evaluate()
    body = json.dumps(result,indent=2)
    if args.output:
        with args.output.open("x",encoding="utf8") as stream:
            stream.write(body+"\n")
    print(body)
    sys.exit(int(not result["ok"]))
