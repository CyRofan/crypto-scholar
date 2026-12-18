"""Disposable project-local memoization. Never used to authorize an event."""
import hashlib
import sys
from pathlib import Path

from engine import CURRENT_CONTRACT
from storage import atomic, checksum, encode, parse

TOOLS = Path(__file__).resolve().parent
LIMIT = 2 * 1024 * 1024


def implementation():
    paths = [TOOLS/"publication.py", TOOLS/"diagnostic_cache.py", TOOLS/"harness.py",
             *sorted((TOOLS/"crypto_checks").glob("*.py")),
             TOOLS.parent/"prompts/review/manuscript-auditor.md",
             TOOLS.parent/"prompts/writing/writer.md"]
    return checksum([(p.name, hashlib.sha256(p.read_bytes()).hexdigest()) for p in paths])


class DiagnosticCache:
    def __init__(self, root, role, policy=None, enabled=True):
        self.folder = root.resolve() / ".harness-cache"
        self.enabled = enabled
        self.hits = self.misses = self.bypasses = 0
        self.namespace = None
        if enabled:
            try:
                self.namespace = checksum([CURRENT_CONTRACT, sys.version, role, policy, implementation()])
            except OSError:
                self.enabled = False

    def stats(self):
        count = self.hits + self.misses
        return dict(hits=self.hits, misses=self.misses, bypasses=self.bypasses,
                    hit_rate=self.hits/count if count else None)

    def get(self, operation, inputs, compute):
        try:
            safe = self.enabled and not self.folder.is_symlink() and self.folder.resolve() == self.folder
        except (RuntimeError, OSError):
            safe = False
        if not safe:
            self.bypasses += 1
            return compute()
        key = checksum([self.namespace, operation, inputs])
        path = self.folder / (key + ".json")
        try:
            if path.is_file() and not path.is_symlink() and path.stat().st_size <= LIMIT:
                entry = parse(path.read_text(encoding="utf8"))
                if entry["checksum"] == checksum([key, entry["value"]]):
                    self.hits += 1
                    return entry["value"]
        except (ValueError, OSError, KeyError, TypeError, RecursionError):
            pass
        self.misses += 1
        result = compute()
        try:
            payload = encode(dict(checksum=checksum([key, result]), value=result))
            if len(payload.encode()) <= LIMIT:
                self.folder.mkdir(mode=0o700, exist_ok=True)
                if self.folder.resolve() == self.folder:
                    atomic(path, payload)
        except (ValueError, OSError, TypeError):
            pass
        return result
