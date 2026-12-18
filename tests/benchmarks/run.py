"""Run from the repository root with python -B tests/benchmarks/run.py."""
import argparse
import json
import sys
import tempfile
from pathlib import Path
from statistics import median
from time import perf_counter

TESTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TESTS.parent/"tools"))
sys.path.insert(0, str(TESTS))
import harness
from benchmarks import benchmark_archive, benchmark_pack, benchmark_preflight, benchmark_replay, benchmark_scheduler


def run(repetitions=3):
    if not 1 <= repetitions <= 50:
        raise ValueError("repetitions must be 1..50")

    def measure(fn, count=repetitions):
        elapsed = []
        for _ in range(count):
            start = perf_counter()
            result = fn()
            elapsed.append(1000*(perf_counter()-start))
        return result, round(median(elapsed), 3)

    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        root = base/"demo"
        harness.make(base, "demo")
        fixtures = json.loads((TESTS/"fixtures/history/events.json").read_text(encoding="utf8"))[:17]
        for row in fixtures:
            for name in row["files"]:
                path = root/name
                path.parent.mkdir(parents=True, exist_ok=True)
                if not path.exists():
                    path.write_text((name+"\n") * (800 if name.startswith(("sources/", "proofs/")) else 1))
        actions = [row["action"] for row in fixtures] + [dict(op="note",text=str(n)) for n in range(100)]
        harness.execute(base, "demo", "apply", at=0, actions=actions)
        return dict(repetitions=repetitions, statistic="median", python=sys.version.split()[0],
                    pack=benchmark_pack.run(base, measure), replay=benchmark_replay.run(base, measure),
                    scheduler=benchmark_scheduler.run(base, measure), preflight=benchmark_preflight.run(base, measure),
                    archive=benchmark_archive.run(base, measure))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--repetitions", type=int, default=3)
    result = run(parser.parse_args().repetitions)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    sys.exit(int(bool(result["preflight"].get("false_clearance"))))
