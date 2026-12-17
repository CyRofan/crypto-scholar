"""Offline scorer for lattice-proof-v1. No network, model calls or writes."""

import argparse
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
VERDICTS = frozenset(("FLAW", "VALID", "U"))
CLASSES = frozenset("QIRPVU")


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def answer_key():
    return read(HERE / "keys" / "primary.json")


def score(key, answers, failures=None):
    seen = {}
    for row in answers:
        item = row["id"]
        verdict = row["verdict"]
        cls = row["class"]
        if item not in key or item in seen or verdict not in VERDICTS or cls not in CLASSES:
            raise ValueError(f"unexpected or duplicate row: {row}")
        if not row.get("reason") or not row.get("limit"):
            raise ValueError(f"incomplete answer: {item}")
        if verdict == "VALID" and cls != "V":
            raise ValueError(f"inconsistent VALID class: {row}")
        if verdict == "FLAW" and cls not in "QIRP":
            raise ValueError(f"inconsistent FLAW class: {row}")
        seen[item] = (verdict, cls)
    if failures is not None and not set(failures) <= key.keys():
        raise ValueError("evidence annotation outside test set")
    out = {
        "n": len(key),
        "exact_verdict": 0,
        "exact_class": 0,
        "flaws": 0,
        "flaw_detected": 0,
        "valids": 0,
        "false_reject": 0,
        "unknown": 0,
        "errors": {},
        "by_class": {k: [0, 0] for k in "QIRPV"},
    }
    for item, exp in key.items():
        exp_v, exp_c = exp["verdict"], exp["class"]
        pred_v, pred_c = seen.get(item, ("U", "U"))
        out["by_class"][exp_c][1] += 1
        out["unknown"] += pred_v == "U"
        if pred_v == exp_v:
            out["exact_verdict"] += 1
        if pred_v == exp_v and pred_c == exp_c:
            out["exact_class"] += 1
            out["by_class"][exp_c][0] += 1
        else:
            out["errors"][item] = f"{exp_v}/{exp_c}->{pred_v}/{pred_c}"
        if exp_v == "FLAW":
            out["flaws"] += 1
            out["flaw_detected"] += pred_v == "FLAW"
        else:
            out["valids"] += 1
            out["false_reject"] += pred_v == "FLAW"
    if failures is not None:
        out["exact_with_evidence"] = sum(
            seen.get(i) == (exp["verdict"], exp["class"]) and i not in failures
            for i, exp in key.items()
        )
    return out


def evaluate(answers_path, grades_path=None):
    key = answer_key()
    cases = read(HERE / "cases" / "main.json")
    case_ids = {row["id"] for row in cases}
    if case_ids != set(key):
        raise ValueError("cases and keys mismatch")
    answers = read(answers_path)
    failures = None
    if grades_path is not None:
        grades = read(grades_path)
        if not key.keys() <= grades.keys():
            raise ValueError("missing manual evidence review")
        failures = {i for i in key if grades[i] != "pass"}
    return score(key, answers, failures)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--answers", type=Path, help="JSON file of blind-review answers")
    cli.add_argument("--grades", type=Path, help="Optional manual evidence grades JSON")
    args = cli.parse_args()
    if args.answers:
        print(json.dumps(evaluate(args.answers, args.grades), ensure_ascii=False))
    else:
        key = answer_key()
        cases = read(HERE / "cases" / "main.json")
        summary = {
            "suite": "lattice-proof-v1",
            "cases": len(cases),
            "flaws": sum(v["verdict"] == "FLAW" for v in key.values()),
            "valids": sum(v["verdict"] == "VALID" for v in key.values()),
            "by_class": {c: sum(v["class"] == c for v in key.values()) for c in "QIRPV"},
            "status": "ready_for_blind_runs",
        }
        print(json.dumps(summary, ensure_ascii=False))
