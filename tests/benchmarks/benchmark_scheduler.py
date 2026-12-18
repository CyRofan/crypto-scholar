from engine import build_plan, task_usage
from storage import load


def run(base, measure):
    journal, state, _ = load(base/"demo")
    plan, ms = measure(lambda: build_plan(state, journal["header"]["created"]))
    return dict(wall_time_ms=ms, stage=plan["stage"], reported_usage=task_usage(state) or None,
                reported_input_tokens=None, reported_output_tokens=None,
                reopen_count=sum(r["action"]["op"] == "reopen" for r in journal["events"]))
