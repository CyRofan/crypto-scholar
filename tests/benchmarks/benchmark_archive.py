import tempfile
from pathlib import Path
from statistics import median
from unittest.mock import patch
from .benchmark_preflight import pdf
from time import perf_counter
import archives
from checks import evidence


def run(base, measure):
    root = base/"experiments"
    root.mkdir()
    jobs, files = {}, {}
    for i in (1,2):
        script = f"x{i}.py"
        (root/script).write_text("import sys, time\ntime.sleep(0.04)\nsys.stdout.buffer.write(sys.stdin.buffer.read())")
        (root/f"in{i}").write_bytes(f"data{i}".encode())
        (root/f"out{i}").write_bytes(f"data{i}".encode())
        jobs[f"X0{i}@1"] = dict(script=script,input=f"in{i}",output=f"out{i}",seed="1",tolerance=0)
    for path in root.iterdir():
        files[path.name] = evidence(root, path.name)

    def one(key):
        exp = jobs[key]
        start = perf_counter()
        result = archives.run_experiment(root, files, key, exp, files[exp["script"]])
        if not result["ok"]:
            raise AssertionError(result)
        return (perf_counter()-start)*1000

    _, sequential = measure(lambda: [one(k) for k in jobs])
    durations = []
    original = archives.run_experiment

    def timed(*args):
        start = perf_counter()
        result = original(*args)
        durations.append((perf_counter()-start)*1000)
        return result

    with patch.object(archives, "run_experiment", timed):
        rows, concurrent = measure(lambda: archives.rerun_all(root, files, jobs))
    if not all(row["ok"] for row in rows):
        raise AssertionError(rows)
    critical = median(max(durations[i:i+2]) for i in range(0,len(durations),2))
    (root/"main.pdf").write_bytes(pdf())
    (root/"claims.json").write_text('[{"node":"X01@1"},{"node":"X02@1"}]')
    for path in ("main.pdf","claims.json"):
        files[path] = evidence(root, path)
    state = dict(nodes={"M01@1":dict(pdf="main.pdf", preflight=dict(mapping="claims.json"))},
                 manuscript="M01@1", outline={}, writing=dict(claims=[]), venue=dict(version="v1",policy={}),
                 final=dict(eligibility="internal-only", assessment={}, packages=dict(
                     internal=files, anonymous={"main.pdf":files["main.pdf"]})))
    approved = [files[e["script"]] for e in jobs.values()]

    def roundtrip():
        with tempfile.TemporaryDirectory() as tmp:
            receipt = archives.build_archives(root, state, files, jobs, Path(tmp))
            verified = archives.verify_bundle(Path(tmp),receipt["sha256"],approved)
            if not receipt["ok"] or not verified["ok"]:
                raise AssertionError("bundle rerun failed")
            return len(receipt["reruns"]) + len(verified["reruns"])

    total, bundle_ms = measure(roundtrip)
    return dict(sequential_ms=sequential, wall_time_ms=concurrent, critical_path_ms=round(critical,3),
                rerun_count=len(rows), bundle_roundtrip_ms=bundle_ms, bundle_reruns=total, synthetic_delay_ms=40)
