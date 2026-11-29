"""SQLite conversation store. Only text turns are kept (never audio).

Retention: conversations are kept until the user deletes them (no automatic expiry).
Deletion: one transaction removes the session and its messages; secure_delete overwrites the freed database pages,
the WAL is checkpointed and truncated, and the id is written to the deletion ledger so a restored backup cannot
bring it back. File-system or SSD remnants and existing backups are outside SQLite's control (see docs).
"""
from __future__ import annotations

import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from app.ledger import DeletionLedger

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
  id TEXT PRIMARY KEY, language TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS turns (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
  role TEXT NOT NULL CHECK (role IN ('user','assistant')),
  text TEXT NOT NULL,
  kind TEXT NOT NULL DEFAULT 'chat',
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS turns_session ON turns(session_id, id);
CREATE TABLE IF NOT EXISTS recovery_codes (
  device_id TEXT PRIMARY KEY, code_hash TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS consents (
  device_id TEXT PRIMARY KEY, notice_version TEXT NOT NULL, accepted_at TEXT NOT NULL
);
-- Append-only consent audit trail. Never holds conversation text: only a pseudonymous browser id (HMAC), the event,
-- the notice version and the time. device_id is NULL for anonymised withdrawal events.
CREATE TABLE IF NOT EXISTS consent_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  device_id TEXT,
  event TEXT NOT NULL CHECK (event IN ('notice_presented','consent_given','consent_withdrawn')),
  notice_version TEXT NOT NULL,
  at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS consent_presented_once
  ON consent_events(device_id, notice_version) WHERE event = 'notice_presented';
"""
CONSENT_EVENTS = ("notice_presented", "consent_given", "consent_withdrawn")
# Columns added after the first release; created on startup if missing. Existing rows keep NULL owners.
MIGRATIONS = {"device_id": "TEXT", "title": "TEXT", "updated_at": "TEXT"}
HEX = set("0123456789abcdef")


def valid_id(value: str | None) -> bool:
    """Session ids are 32 lowercase hex characters (uuid4().hex)."""
    return bool(value) and len(value) == 32 and set(value) <= HEX


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    """Conversations belong to an anonymous device id (an HMAC of the browser's cookie token)."""

    def __init__(self, path: Path, ledger: DeletionLedger | None = None) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self.ledger = ledger or DeletionLedger(path.parent / "deletions.jsonl")
        with self._conn() as c:
            c.execute("PRAGMA journal_mode = WAL")
            c.executescript(SCHEMA)
            have = {r["name"] for r in c.execute("PRAGMA table_info(sessions)")}
            for col, typ in MIGRATIONS.items():
                if col not in have:
                    c.execute(f"ALTER TABLE sessions ADD COLUMN {col} {typ}")  # noqa: S608 (fixed names)
            c.execute("CREATE INDEX IF NOT EXISTS sessions_device ON sessions(device_id, updated_at)")
        # Health conversations: owner-only file permissions (the WAL/SHM files follow the process umask, see run.sh).
        for f in (path, Path(str(path) + "-wal"), Path(str(path) + "-shm")):
            if f.exists():
                os.chmod(f, 0o600)

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        c = sqlite3.connect(self.path, timeout=10)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys = ON")
        c.execute("PRAGMA secure_delete = ON")  # overwrite deleted content inside the database file
        try:
            yield c
            c.commit()
        except Exception:
            c.rollback()
            raise
        finally:
            c.close()

    def _checkpoint(self) -> None:
        """Fold the WAL back into the database and truncate it, so deleted text does not linger in the WAL file."""
        with self._conn() as c:
            c.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    # ---- sessions ----
    def create(self, language: str, device: str) -> str:
        sid = uuid.uuid4().hex
        ts = now()
        with self._conn() as c:
            c.execute("INSERT INTO sessions (id, language, created_at, updated_at, device_id) VALUES (?,?,?,?,?)",
                      (sid, language, ts, ts, device))
        return sid

    def resume(self, sid: str, language: str, device: str) -> bool:
        """Re-create a well-formed session id this server instance has not seen (serverless cold start)."""
        if not valid_id(sid):
            return False
        ts = now()
        with self._conn() as c:
            c.execute("INSERT OR IGNORE INTO sessions (id, language, created_at, updated_at, device_id) "
                      "VALUES (?,?,?,?,?)", (sid, language, ts, ts, device))
        return self.owned(sid, device)

    def exists(self, sid: str) -> bool:
        with self._conn() as c:
            return c.execute("SELECT 1 FROM sessions WHERE id=?", (sid,)).fetchone() is not None

    def owned(self, sid: str, device: str) -> bool:
        with self._conn() as c:
            return c.execute("SELECT 1 FROM sessions WHERE id=? AND device_id=?", (sid, device)).fetchone() is not None

    def add(self, sid: str, role: str, text: str, kind: str = "chat") -> None:
        ts = now()
        with self._conn() as c:
            c.execute("INSERT INTO turns (session_id, role, text, kind, created_at) VALUES (?,?,?,?,?)",
                      (sid, role, text, kind, ts))
            c.execute("UPDATE sessions SET updated_at=? WHERE id=?", (ts, sid))
            if role == "user":
                c.execute("UPDATE sessions SET title=? WHERE id=? AND title IS NULL", (text[:80], sid))

    def history(self, sid: str) -> list[dict[str, str]]:
        with self._conn() as c:
            rows = c.execute("SELECT role, text, kind, created_at FROM turns WHERE session_id=? ORDER BY id",
                             (sid,)).fetchall()
        return [dict(r) for r in rows]

    def list(self, device: str, limit: int = 200) -> list[dict[str, object]]:
        """This device's conversations that have at least one question, newest first."""
        with self._conn() as c:
            rows = c.execute(
                "SELECT s.id, s.title, s.language, s.created_at, s.updated_at, "
                "(SELECT COUNT(*) FROM turns t WHERE t.session_id=s.id AND t.role='user') AS questions "
                "FROM sessions s WHERE s.device_id=? AND s.title IS NOT NULL "
                "ORDER BY s.updated_at DESC LIMIT ?", (device, limit)).fetchall()
        return [dict(r) for r in rows]

    def count(self, sid: str) -> int:
        with self._conn() as c:
            return c.execute("SELECT COUNT(*) FROM turns WHERE session_id=? AND role='user'", (sid,)).fetchone()[0]

    def rename(self, sid: str, device: str, title: str) -> bool:
        with self._conn() as c:
            return c.execute("UPDATE sessions SET title=? WHERE id=? AND device_id=?",
                             (title, sid, device)).rowcount > 0

    def delete(self, sid: str, device: str) -> bool:
        with self._conn() as c:
            ok = c.execute("DELETE FROM sessions WHERE id=? AND device_id=?", (sid, device)).rowcount > 0
        if ok:
            self.ledger.record([sid])
            self._checkpoint()
        return ok

    def delete_all(self, device: str) -> int:
        with self._conn() as c:
            sids = [r["id"] for r in c.execute("SELECT id FROM sessions WHERE device_id=?", (device,))]
            c.execute("DELETE FROM sessions WHERE device_id=?", (device,))
        self.ledger.record(sids)
        self._checkpoint()
        return len(sids)

    def delete_ids(self, sids: list[str]) -> int:
        """Operator deletion of specific sessions (e.g. orphans)."""
        with self._conn() as c:
            n = sum(c.execute("DELETE FROM sessions WHERE id=?", (s,)).rowcount for s in sids)
        self.ledger.record(sids)
        self._checkpoint()
        return n

    # ---- identity: recovery, consent, moving ownership ----
    def move_device(self, old: str, new: str) -> None:
        with self._conn() as c:
            c.execute("UPDATE sessions SET device_id=? WHERE device_id=?", (new, old))
            if not c.execute("SELECT 1 FROM consents WHERE device_id=?", (new,)).fetchone():
                c.execute("UPDATE consents SET device_id=? WHERE device_id=?", (new, old))
            c.execute("DELETE FROM consents WHERE device_id=?", (old,))
            c.execute("DELETE FROM recovery_codes WHERE device_id=?", (old,))
            c.execute("UPDATE OR IGNORE consent_events SET device_id=? WHERE device_id=?", (new, old))
            c.execute("DELETE FROM consent_events WHERE device_id=?", (old,))  # duplicates of 'presented' only

    def set_recovery(self, device: str, code_hash: str) -> None:
        with self._conn() as c:
            c.execute("INSERT INTO recovery_codes (device_id, code_hash, created_at) VALUES (?,?,?) "
                      "ON CONFLICT(device_id) DO UPDATE SET code_hash=excluded.code_hash, "
                      "created_at=excluded.created_at", (device, code_hash, now()))

    def has_recovery(self, device: str) -> bool:
        with self._conn() as c:
            return c.execute("SELECT 1 FROM recovery_codes WHERE device_id=?", (device,)).fetchone() is not None

    def take_recovery(self, code_hash: str) -> str | None:
        """Find and consume a recovery code (single use). Returns the device it belonged to."""
        with self._conn() as c:
            row = c.execute("SELECT device_id FROM recovery_codes WHERE code_hash=?", (code_hash,)).fetchone()
            if not row:
                return None
            c.execute("DELETE FROM recovery_codes WHERE code_hash=?", (code_hash,))
            return row["device_id"]

    def consent(self, device: str) -> str | None:
        with self._conn() as c:
            row = c.execute("SELECT notice_version FROM consents WHERE device_id=?", (device,)).fetchone()
        return row["notice_version"] if row else None

    def consent_event(self, device: str | None, event: str, version: str) -> None:
        """Record a consent event (no content). 'notice_presented' is stored once per browser and notice version."""
        if event not in CONSENT_EVENTS:
            raise ValueError(event)
        with self._conn() as c:
            c.execute("INSERT OR IGNORE INTO consent_events (device_id, event, notice_version, at) VALUES (?,?,?,?)",
                      (device, event, version, now()))

    def consent_events(self, device: str | None = None) -> list[dict[str, object]]:
        with self._conn() as c:
            rows = c.execute("SELECT device_id, event, notice_version, at FROM consent_events WHERE "
                             "(? IS NULL OR device_id=?) ORDER BY id", (device, device)).fetchall()
        return [dict(r) for r in rows]

    def set_consent(self, device: str, version: str) -> None:
        with self._conn() as c:
            c.execute("INSERT INTO consents (device_id, notice_version, accepted_at) VALUES (?,?,?) "
                      "ON CONFLICT(device_id) DO UPDATE SET notice_version=excluded.notice_version, "
                      "accepted_at=excluded.accepted_at", (device, version, now()))
        self.consent_event(device, "consent_given", version)

    def forget_device(self, device: str, version: str = "", keep_audit: bool = False) -> int:
        """Withdraw consent: delete all conversations, the recovery code and the current-consent record.

        keep_audit=False (default, matches the current privacy notice): this browser's consent events are erased too
        and only an anonymous 'consent_withdrawn' event (version + time, no browser id) is kept as a count.
        keep_audit=True keeps the pseudonymous event trail as proof of consent; enable only after legal review and
        a matching notice change (setting CONSENT_AUDIT_AFTER_WITHDRAWAL)."""
        n = self.delete_all(device)
        with self._conn() as c:
            version = version or (c.execute("SELECT notice_version FROM consents WHERE device_id=?", (device,))
                                  .fetchone() or {"notice_version": ""})["notice_version"]
            c.execute("DELETE FROM recovery_codes WHERE device_id=?", (device,))
            c.execute("DELETE FROM consents WHERE device_id=?", (device,))
            if not keep_audit:
                c.execute("DELETE FROM consent_events WHERE device_id=?", (device,))
        self.consent_event(device if keep_audit else None, "consent_withdrawn", version)
        return n

    def prune_consent_events(self, days: int) -> int:
        """Drop 'notice_presented' rows older than `days` for browsers that never consented (visitors who left)."""
        cutoff = datetime.fromtimestamp(datetime.now(timezone.utc).timestamp() - days * 86400, timezone.utc)
        with self._conn() as c:
            return c.execute(
                "DELETE FROM consent_events WHERE event='notice_presented' AND at < ? AND device_id NOT IN "
                "(SELECT device_id FROM consent_events WHERE event='consent_given' AND device_id IS NOT NULL)",
                (cutoff.isoformat(timespec="seconds"),)).rowcount

    # ---- operator tools ----
    def orphans(self) -> list[dict[str, object]]:
        """Sessions with no valid owner (created before device identities, or by an older id scheme)."""
        with self._conn() as c:
            rows = c.execute(
                "SELECT s.id, s.created_at, s.updated_at, "
                "(SELECT COUNT(*) FROM turns t WHERE t.session_id=s.id AND t.role='user') AS questions "
                "FROM sessions s WHERE s.device_id IS NULL OR length(s.device_id) != 64 "
                "ORDER BY s.created_at").fetchall()
        return [dict(r) for r in rows]

    def adopt(self, sids: list[str], device: str) -> int:
        with self._conn() as c:
            return sum(c.execute("UPDATE sessions SET device_id=? WHERE id=? AND "
                                 "(device_id IS NULL OR length(device_id) != 64)", (device, s)).rowcount for s in sids)

    def stats(self) -> dict[str, int]:
        with self._conn() as c:
            def q(sql: str) -> int:
                return c.execute(sql).fetchone()[0]
            return {"sessions": q("SELECT COUNT(*) FROM sessions"), "turns": q("SELECT COUNT(*) FROM turns"),
                    "devices": q("SELECT COUNT(DISTINCT device_id) FROM sessions WHERE length(device_id)=64"),
                    "orphans": q("SELECT COUNT(*) FROM sessions WHERE device_id IS NULL OR length(device_id)!=64"),
                    "recovery_codes": q("SELECT COUNT(*) FROM recovery_codes"),
                    "consents": q("SELECT COUNT(*) FROM consents"),
                    "consent_events": q("SELECT COUNT(*) FROM consent_events")}
