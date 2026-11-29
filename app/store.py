"""SQLite conversation store. Only text turns are kept (never audio); a session can be deleted by the user."""
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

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
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as c:
            c.executescript(SCHEMA)

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        c = sqlite3.connect(self.path)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys = ON")
        try:
            yield c
            c.commit()
        finally:
            c.close()

    def create(self, language: str) -> str:
        sid = uuid.uuid4().hex
        with self._conn() as c:
            c.execute("INSERT INTO sessions (id, language, created_at) VALUES (?,?,?)",
                      (sid, language, now()))
        return sid

    def resume(self, sid: str, language: str) -> bool:
        """Re-create a well-formed session id this server instance has not seen (serverless cold start)."""
        if not (len(sid) == 32 and all(ch in "0123456789abcdef" for ch in sid)):
            return False
        with self._conn() as c:
            c.execute("INSERT OR IGNORE INTO sessions (id, language, created_at) VALUES (?,?,?)",
                      (sid, language, now()))
        return True

    def exists(self, sid: str) -> bool:
        with self._conn() as c:
            return c.execute("SELECT 1 FROM sessions WHERE id=?", (sid,)).fetchone() is not None

    def add(self, sid: str, role: str, text: str, kind: str = "chat") -> None:
        with self._conn() as c:
            c.execute("INSERT INTO turns (session_id, role, text, kind, created_at) VALUES (?,?,?,?,?)",
                      (sid, role, text, kind, now()))

    def history(self, sid: str) -> list[dict[str, str]]:
        with self._conn() as c:
            rows = c.execute("SELECT role, text, kind, created_at FROM turns WHERE session_id=? ORDER BY id",
                             (sid,)).fetchall()
        return [dict(r) for r in rows]

    def count(self, sid: str) -> int:
        with self._conn() as c:
            return c.execute("SELECT COUNT(*) FROM turns WHERE session_id=? AND role='user'", (sid,)).fetchone()[0]

    def delete(self, sid: str) -> bool:
        with self._conn() as c:
            return c.execute("DELETE FROM sessions WHERE id=?", (sid,)).rowcount > 0
