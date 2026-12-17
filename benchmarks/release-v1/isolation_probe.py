"""Test only synthetic files in a temporary directory."""

import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from isolation import restricted_python

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    (root / "outside").write_text("hidden")
    inside = root / "input"
    inside.mkdir()
    (inside / "allowed").write_text("ok")
    script = inside / "reader.py"
    script.write_text("""
from pathlib import Path
assert Path('allowed').read_text() == 'ok'
try:
    Path('../outside').read_text()
except PermissionError:
    print('read allowed, outside denied')
else:
    raise RuntimeError('unexpected access')
""")
    subprocess.run(
        restricted_python(script, root / "outside"), cwd=inside, env={}, check=True, timeout=10
    )
