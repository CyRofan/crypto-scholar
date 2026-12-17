"""Offline, answer-side scoring. No network, model calls or writes."""

import argparse
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
COVER = frozenset("DIG")
GROUP_FILES = {"A": "main-a.json", "B": "main-b.json", "H": "holdout.json", "X": "extension.json"}


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def score(key, answers, failures=None):
    labels = {}
    for row in answers:
        item, label = row["id"], row["label"]
        if item not in key or item in labels or label not in (*COVER, "N", "U"):
            raise ValueError(f"unexpected or duplicate row: {row}")
        if not isinstance(row["refs"], list) or not row["reason"] or not row["limit"]:
            raise ValueError(f"incomplete answer: {item}")
        labels[item] = label
    if failures is not None and not set(failures) <= key.keys():
        raise ValueError("evidence annotation outside test set")
    out = {
        "n": len(key),
        "exact": 0,
        "covered": 0,
        "positives": 0,
        "false_cover": 0,
        "controls": 0,
        "unknown": 0,
        "errors": {},
        "by_class": {k: [0, 0] for k in "DIGN"},
    }
    for item, expected in key.items():
        predicted = labels.get(item, "U")
        out["by_class"][expected][1] += 1
        out["unknown"] += predicted == "U"
        if expected == predicted:
            out["exact"] += 1
            out["by_class"][expected][0] += 1
        else:
            out["errors"][item] = f"{expected}->{predicted}"
        if expected in COVER:
            out["positives"] += 1
            out["covered"] += predicted in COVER
        else:
            out["controls"] += 1
            out["false_cover"] += predicted in COVER
    if failures is not None:
        out["exact_with_evidence"] = sum(
            labels.get(i) == k and i not in failures for i, k in key.items()
        )
    return out


def answer_key():
    key = read(HERE / "keys" / "primary.json")
    key.update(read(HERE / "keys" / "extension.json"))
    return key


def evaluate(path, groups, annotated):
    key = answer_key()
    expected, answers = {}, []
    for g in groups:
        filename = GROUP_FILES[g]
        ids = {row["id"] for row in read(HERE / "cases" / filename)}
        if ids.intersection(expected):
            raise ValueError("group overlap")
        expected.update({item: key[item] for item in sorted(ids)})
        response = path / filename
        if not annotated and not response.exists():
            response = path / f"{g}.json"  # Earlier externally supplied answer sets.
        batch = read(response)
        if any(row["id"] not in ids for row in batch):
            raise ValueError(f"wrong group {g}")
        answers.extend(batch)
    failures = None
    if annotated:
        grades = read(path / "evidence-grades.json")
        if not expected.keys() <= grades.keys():
            raise ValueError("missing manual evidence review")
        failures = {i for i in expected if grades[i] != "pass"}
    return score(expected, answers, failures)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--answers", type=Path, help="Directory with answers named like the cases")
    cli.add_argument("--holdout", action="store_true")
    cli.add_argument("--extension", action="store_true")
    args = cli.parse_args()
    if args.answers:
        runs = [(args.answers, "X" if args.extension else "H" if args.holdout else "AB")]
    else:
        runs = [
            (HERE / "results" / version, groups)
            for version in ("baseline", "revised")
            for groups in ("AB", "X")
        ]
        runs.append((HERE / "results" / "revised", "H"))
    for path, groups in runs:
        print(
            path.name,
            groups,
            json.dumps(evaluate(path, groups, not args.answers), ensure_ascii=False),
        )
