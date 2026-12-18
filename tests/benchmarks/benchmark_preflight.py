import shutil
import publication
from diagnostic_cache import DiagnosticCache


def pdf():
    data = b"%PDF-1.4\n"
    offsets = []
    for n, body in enumerate((b"/Type /Catalog /Pages 2 0 R", b"/Type /Pages /Kids [3 0 R] /Count 1",
                              b"/Type /Page /Parent 2 0 R /Resources <<>> /MediaBox [0 0 600 800]"), 1):
        offsets.append(len(data))
        data += str(n).encode()+b" 0 obj <<"+body+b">> endobj\n"
    start = len(data)
    data += b"xref\n0 4\n0000000000 65535 f \n"
    for pos in offsets:
        data += b"%010d 00000 n \n" % pos
    return data + b"trailer << /Root 1 0 R /Size 4 >>\nstartxref\n%d\n%%%%EOF\n" % start


def run(base, measure):
    if not shutil.which("pdfinfo"):
        return dict(skipped="pdfinfo missing")
    root = base/"paper"
    root.mkdir()
    item = dict(source="main.tex", pdf="main.pdf", log="main.log", mapping="claims.json", visual_limit=6)
    state = dict(venue=dict(policy={"class":"article","pages":5,"anonymous":True,"sections":[]}),
                 nodes={"C01@1":dict(file="claim")}, writing=dict(claims=["C01@1"]))
    (root/"main.pdf").write_bytes(pdf())
    (root/"main.log").write_text("Output written on main.pdf")
    (root/"claims.json").write_text('[{"node":"C01@1","label":"main"}]')
    tex = (r"\documentclass{article}\begin{document}\section{Introduction}\label{main}" +
           "\n\n".join(f"Example {n} illustrates a short section about the meaning of the results."
                       for n in range(150)) + r"\end{document}")
    path = root/"main.tex"
    path.write_text(tex)

    def check(enabled=True):
        cache = DiagnosticCache(root, "preflight-manuscript", state["venue"]["policy"], enabled)
        return publication.preflight(root, state, item, cache=cache)

    result, uncached = measure(lambda: check(False))
    cold, cold_ms = measure(check, 1)
    warm, warm_ms = measure(check)
    def body(row):
        return {k:v for k,v in row.items() if k != "cache"}
    if not result["ok"] or body(result) != body(cold) or body(result) != body(warm):
        raise AssertionError("cache changed diagnostics")
    failures = 0
    for bad in ("HTTP 403", "strictly non-negative", "speedup of -5"):
        path.write_text(tex.replace("Example 0", bad))
        failures += int(check()["ok"])
    return dict(uncached_ms=uncached, cold_ms=cold_ms, wall_time_ms=warm_ms, cache_hit_rate=warm["cache"]["hit_rate"],
                negative_cases=3, false_clearance=failures)
