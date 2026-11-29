"""Deletion ledger: makes deletions stick even if an older backup is restored.

Every deleted conversation id is appended here as a SHA-256 hash (no content, no device link). Restoring a backup
re-applies the ledger, so conversations a user deleted cannot come back. Entries are kept longer than the backup
retention period, after which no backup can contain those conversations any more.
"""
import hashlib
import json
import os
import time
from pathlib import Path


def sid_hash(sid: str) -> str:
    return hashlib.sha256(sid.encode()).hexdigest()


class DeletionLedger:
    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)

    def record(self, sids: list[str]) -> None:
        if not sids:
            return
        now = int(time.time())
        lines = "".join(json.dumps({"t": now, "sid": sid_hash(s)}) + "\n" for s in sids)
        fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "a") as f:
            f.write(lines)
            f.flush()
            os.fsync(f.fileno())

    def hashes(self) -> set[str]:
        if not self.path.exists():
            return set()
        out = set()
        for line in self.path.read_text().splitlines():
            try:
                out.add(json.loads(line)["sid"])
            except (ValueError, KeyError):
                continue
        return out

    def prune(self, keep_days: int) -> int:
        """Drop entries older than keep_days (only safe once no backup is older than that)."""
        if not self.path.exists():
            return 0
        cutoff = time.time() - keep_days * 86400
        keep, dropped = [], 0
        for line in self.path.read_text().splitlines():
            try:
                if json.loads(line)["t"] >= cutoff:
                    keep.append(line)
                else:
                    dropped += 1
            except (ValueError, KeyError):
                dropped += 1
        tmp = self.path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write("".join(k + "\n" for k in keep))
        os.replace(tmp, self.path)
        return dropped
