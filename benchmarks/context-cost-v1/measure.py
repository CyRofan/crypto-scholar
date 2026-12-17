"""Compare local JSON output on synthetic inputs. No project or model access."""
import argparse
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import harness


def dispatch(combined):
    with TemporaryDirectory() as directory:
        root = Path(directory).resolve()
        harness.make(root, "demo")
        actions = [
            {"op": "scope", "domain": "密码学", "profiles": ["foundations"],
             "user": "比较证明中的具体优势损失"},
            {"op": "note", "text": "检查查询预算与安全目标"},
        ]
        for rev, action in enumerate(actions):
            reply = harness.execute(root, "demo", "apply", rev, [action], with_plan=combined)
            if not combined:
                yield reply
                reply = harness.plan(root, "demo")
            yield reply


def games(combined):
    chain = [
        {"from": "G0", "to": "G1", "kind": "identical_until_bad",
         "bad_event": "collision", "delta": "q^2 / 2^256"},
        {"from": "G1", "to": "G2", "kind": "computational",
         "assumption": "PRF", "delta": "eps"},
    ]
    cases = [
        {"id": str(i), "substitutions": {"q": f"2^{i}", "eps": "2^-160"}, "target_bits": 128}
        for i in (16, 32, 48, 64, 96, 128)
    ]
    if combined:
        yield harness.crypto(dict(mode="game_sweep", games=chain, cases=cases))
    else:
        for case in cases:
            yield harness.crypto(dict(mode="game_hop", games=chain, target_bits=case["target_bits"],
                                      substitutions=case["substitutions"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--encoding", help="optional installed tiktoken encoding (may download vocabulary)")
    args = parser.parse_args()
    size = len
    if args.encoding:
        import tiktoken
        encode = tiktoken.get_encoding(args.encoding).encode_ordinary
        size = lambda s: len(encode(s))
    for workload in (dispatch, games):
        old, new = [sum(size(harness.encode(row) + "\n") for row in workload(flag))
                    for flag in (False, True)]
        print(workload.__name__, args.encoding or "characters", old, new, f"{1-new/old:.1%}")
