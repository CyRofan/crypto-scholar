import harness
from storage import encode
from unittest.mock import patch


def run(base, measure):
    def batch():
        return [harness.pack(base, "demo", "summarizer", route=route) for route in ("A", "B")]

    def summary(packets):
        seen = set()
        unique = repeated = count = 0
        for p in packets:
            count += len(encode(p).encode())
            for path, sha in p["inputs"].items():
                size = (base/"demo"/path).stat().st_size
                if sha in seen:
                    repeated += size
                else:
                    unique += size
                    seen.add(sha)
        return dict(pack_bytes=count, unique_input_bytes=unique, repeated_input_bytes=repeated,
                    initial_bytes=count+unique+repeated)

    with patch.object(harness, "deferred_paths", lambda _: []):
        full, before = measure(batch)
    layers, after = measure(batch)
    for old, new in zip(full, layers):
        if set(old["inputs"]) != set(new["inputs"]) | set(new["available_on_request"]):
            raise AssertionError("different access scopes")
    return dict(full=dict(summary(full), wall_time_ms=before), layered=dict(summary(layers), wall_time_ms=after))
