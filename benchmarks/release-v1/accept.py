"""Offline synthetic release checks. No real project or model access."""

import argparse
import json
from observations import summarize
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
groups = {
    "workflow-integrity": [
        "test_workflow_gates",
        "test_strict",
        "test_venue_policy",
        "test_delivery.Delivery.test_retarget",
    ],
    "context-isolation": ["test_task_isolation", "test_harness.Project.test_pack_isolation_and_cli"],
    "numeric-proof": ["test_numeric_assertions"],
    "topic-discovery": ["test_discovery", "test_library"],
    "evidence-closure": [
        "test_delivery.Delivery.test_archive",
        "test_delivery.Delivery.test_failed_rerun",
        "test_delivery.Delivery.test_graphics_frozen",
        "test_harness.Project.test_review_and_withdraw_v07_v08",
    ],
    "operations": ["test_operations"],
    "research-recovery": ["test_recovery", "test_delivery.Delivery.test_legacy_three"],
    "manuscript-quality": [
        "test_paper_structure",
        "test_harness.Project.test_audit_manuscript_static_checks_and_cli",
    ],
}


def run(*args, cwd=ROOT):
    return subprocess.run([sys.executable, "-B", *args], cwd=cwd, capture_output=True, text=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--observations", type=Path)
    parser.add_argument(
        "--formal", choices=["lean", "easycrypt", "tamarin-prover"], action="append", default=[]
    )
    args = parser.parse_args()
    observed = summarize(json.loads(args.observations.read_text())) if args.observations else {}
    checks = {}
    for name, tests in groups.items():
        proc = run("-m", "unittest", *tests, cwd=ROOT / "tests")
        checks[name] = proc.returncode == 0
        if proc.returncode:
            print(proc.stderr, file=sys.stderr)
    publication = run("benchmarks/release-v1/publication_paths.py")
    checks["compiled-targets"] = publication.returncode == 0
    if publication.returncode:
        print(publication.stderr, file=sys.stderr)
    cost = run("benchmarks/context-cost-v1/rounds.py")
    doctor = run("tools/harness.py", "doctor", *[v for x in args.formal for v in ("--formal", x)])
    if cost.returncode:
        print(cost.stderr, file=sys.stderr)
    print(
        json.dumps(
            dict(
                synthetic=checks,
                doctor=json.loads(doctor.stdout),
                simulated_cost=[json.loads(line) for line in cost.stdout.splitlines()],
                real_usage={k: v["usage"] for k, v in observed.items()} or None,
                blind_quality={k: v["quality"] for k, v in observed.items()} or None,
                evaluation_scope="independent-records-supplied" if observed else "synthetic-only",
            ),
            ensure_ascii=False,
            indent=2,
        )
    )
    sys.exit(int(not all(checks.values()) or cost.returncode or doctor.returncode))
