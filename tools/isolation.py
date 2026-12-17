"""Scoped macOS restrictions for a local, explicitly approved Python entry."""

import json
import sys
from pathlib import Path

from checks import require


def restricted_python(script, protected):
    require(
        sys.platform == "darwin" and Path("/usr/bin/sandbox-exec").is_file(),
        "当前系统缺少 sandbox-exec，拒绝降级",
    )
    protected = Path(protected).resolve()
    require(not script.resolve().is_relative_to(protected), "脚本副本须位于受保护目录之外")
    path = json.dumps(str(protected), ensure_ascii=False)
    profile = f"""(version 1)
(allow default)
(deny file-read* (subpath {path}))
(deny file-write* network* process-fork)
"""
    return ["/usr/bin/sandbox-exec", "-p", profile, sys.executable, "-I", "-B", "-S", str(script)]
