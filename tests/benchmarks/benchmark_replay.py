from storage import load_checked


def run(base, measure):
    (journal, _, files, issues, matches), ms = measure(lambda: load_checked(base/"demo"))
    if issues or not matches:
        raise AssertionError(issues)
    return dict(events=len(journal["events"]), files=len(files), wall_time_ms=ms)
