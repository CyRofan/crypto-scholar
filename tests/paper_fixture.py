import json


def paper(root, a, claims):
    tex = root / a["source"]
    if not tex.exists() or tex.read_text().startswith("合成 "):
        tex.parent.mkdir(parents=True, exist_ok=True)
        tex.write_text(r"""\documentclass{article}
\begin{document}
\section{Introduction}\label{thm:main}
Result.
\end{document}""")
    pdf = root / a["pdf"]
    data = bytearray(b"%PDF-1.4\n")
    offsets = [b"0000000000 65535 f \n"]
    for i, obj in enumerate(
        [
            "/Type /Catalog /Pages 2 0 R",
            "/Type /Pages /Count 1 /Kids [3 0 R]",
            "/Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources <<>>",
        ],
        1,
    ):
        offsets.append(f"{len(data):010} 00000 n \n".encode())
        data.extend(f"{i} 0 obj <<{obj}>> endobj\n".encode())
    start = len(data)
    data.extend(
        b"xref\n0 4\n"
        + b"".join(offsets)
        + f"trailer << /Size 4 /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n".encode()
    )
    pdf.write_bytes(data)
    (root / a["log"]).write_text("Output written on main.pdf (1 page).")
    (root / a["mapping"]).write_text(json.dumps([dict(node=k, label="thm:main") for k in claims]))
