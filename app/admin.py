"""Operator tools. Run on the Mac that hosts MediMitra:  .venv/bin/python -m app.admin <command>

  genkey               create the backup encryption key file (data/.backup_key, mode 600); never printed
  backup               encrypted snapshot of the database -> data/backups/*.db.enc (no plaintext copy on disk)
  prune                delete backups older than BACKUP_RETENTION_DAYS and ledger entries no backup can need
  restore FILE --yes   restore an encrypted backup (stop the server first); deletions in the ledger are re-applied
  stats                counts only (no content)
  readiness            list what still blocks calling this deployment production-ready
  orphans              conversations with no owner (created before anonymous browser identities existed)
  adopt SID... --yes   give orphans to a new identity; prints a one-time recovery code for the person they belong to
  export-orphans       encrypted export (backup key) of orphaned conversations -> data/exports/, for an owner decision
  delete-orphans --yes permanently delete all orphaned conversations

Backups are encrypted with Fernet (AES-128-CBC + HMAC-SHA256). Keep a copy of the key somewhere other than this Mac:
without it, backups cannot be read; with it, anyone holding the backups can read them.
"""
from __future__ import annotations

import argparse
import os
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from app.config import Settings, get_settings
from app.identity import code_hash, device_hash, load_secret, new_recovery_code, new_token
from app.ledger import DeletionLedger, sid_hash
from app.readiness import blockers
from app.store import Store


def key_file(s: Settings) -> Path:
    kf = Path(s.backup_key_file).expanduser().resolve()
    backups = Path(s.backup_dir).expanduser().resolve()
    if kf == backups or backups in kf.parents:
        sys.exit("BACKUP_KEY_FILE is inside the backup folder. Keep the key away from the encrypted backups.")
    return kf


def load_key(s: Settings) -> Fernet:
    if s.backup_key:
        key = s.backup_key.encode()
    else:
        kf = key_file(s)
        if not kf.exists():
            sys.exit("No backup key. Run: python -m app.admin genkey  (or set BACKUP_KEY)")
        key = kf.read_bytes().strip()
    try:
        return Fernet(key)
    except ValueError:
        sys.exit("The backup key is not a valid key (expected the value written by `genkey`).")


def genkey(s: Settings) -> str:
    kf = key_file(s)
    if s.backup_key or kf.exists():
        return "A backup key already exists; not replacing it (old backups would become unreadable)."
    kf.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(kf.parent, 0o700)
    fd = os.open(kf, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(Fernet.generate_key())
    return f"Backup key written to {kf} (mode 600). Copy it to a password manager; it is not shown here."


def backup(s: Settings) -> Path:
    fernet = load_key(s)
    src = sqlite3.connect(s.db_file)
    mem = sqlite3.connect(":memory:")
    try:
        src.backup(mem)  # consistent snapshot, includes committed WAL content
        raw = mem.serialize()
    finally:
        src.close()
        mem.close()
    out_dir = Path(s.backup_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(out_dir, 0o700)
    out = out_dir / f"medimitra-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.db.enc"
    fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(fernet.encrypt(raw))
    del raw
    return out


def prune(s: Settings) -> tuple[int, int]:
    cutoff = time.time() - s.backup_retention_days * 86400
    removed = 0
    for f in Path(s.backup_dir).glob("*.db.enc"):
        if f.stat().st_mtime < cutoff:
            f.unlink()
            removed += 1
    # Ledger entries must outlive every backup that could contain them: keep retention + 30 days of margin.
    dropped = DeletionLedger(s.data_dir / "deletions.jsonl").prune(s.backup_retention_days + 30)
    dropped += Store(s.db_file).prune_consent_events(s.unconsented_event_days)
    return removed, dropped


def restore(s: Settings, path: Path) -> dict[str, int]:
    try:
        raw = load_key(s).decrypt(path.read_bytes())
    except InvalidToken:
        sys.exit("Cannot decrypt: wrong key or damaged file.")
    raw = bytearray(raw)
    if raw[18:20] == b"\x02\x02":  # snapshot of a WAL-mode database: mark it rollback-journal for in-memory use
        raw[18:20] = b"\x01\x01"
    mem = sqlite3.connect(":memory:")
    mem.deserialize(bytes(raw))
    del raw
    mem.execute("PRAGMA foreign_keys = ON")
    gone = DeletionLedger(s.data_dir / "deletions.jsonl").hashes()
    removed = 0
    for (sid,) in mem.execute("SELECT id FROM sessions").fetchall():
        if sid_hash(sid) in gone:
            mem.execute("DELETE FROM sessions WHERE id=?", (sid,))
            removed += 1
    mem.commit()
    tmp = s.db_file.with_suffix(".restore")
    for p in (tmp, Path(str(tmp) + "-wal"), Path(str(tmp) + "-shm")):
        p.unlink(missing_ok=True)
    dst = sqlite3.connect(tmp)
    dst.execute("PRAGMA secure_delete = ON")
    mem.backup(dst)
    dst.execute("VACUUM")  # drop free pages that held deleted rows
    dst.close()
    mem.close()
    os.chmod(tmp, 0o600)
    for suffix in ("-wal", "-shm"):
        Path(str(s.db_file) + suffix).unlink(missing_ok=True)
    os.replace(tmp, s.db_file)
    left = Store(s.db_file).stats()
    return {"re_deleted_from_backup": removed, **left}


def export_orphans(s: Settings) -> tuple[Path, int]:
    """Encrypt the orphaned conversations (ids, timestamps, turns) to one file; nothing is printed or decrypted here."""
    import json
    fernet = load_key(s)
    store = Store(s.db_file)
    rows = store.orphans()
    payload = {"exported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
               "note": "Orphaned MediMitra conversations (no owner). Owner decision pending: adopt / keep / delete.",
               "conversations": [{**r, "turns": store.history(str(r["id"]))} for r in rows]}
    out_dir = s.data_dir / "exports"
    out_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(out_dir, 0o700)
    out = out_dir / f"orphans-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.json.enc"
    fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(fernet.encrypt(json.dumps(payload, ensure_ascii=False).encode()))
    return out, len(rows)


def main(argv: list[str] | None = None, settings: Settings | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m app.admin", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["genkey", "backup", "prune", "restore", "stats", "orphans", "adopt",
                                        "delete-orphans", "export-orphans", "readiness"])
    ap.add_argument("args", nargs="*")
    ap.add_argument("--yes", action="store_true", help="confirm a destructive or ownership-changing command")
    a = ap.parse_args(argv)
    s = settings or get_settings()

    if a.command == "genkey":
        print(genkey(s))
    elif a.command == "backup":
        print(f"Encrypted backup: {backup(s)}")
    elif a.command == "prune":
        removed, dropped = prune(s)
        print(f"Removed {removed} old backup(s); dropped {dropped} expired ledger/consent-event entr(ies).")
    elif a.command == "restore":
        if len(a.args) != 1 or not a.yes:
            sys.exit("Usage: restore FILE --yes   (stop the server first; this replaces the live database)")
        print(restore(s, Path(a.args[0])))
    elif a.command == "readiness":
        items = blockers(s)
        print("\n".join(f"- {b}" for b in items) if items else "No configuration blockers found.")
        print("Production-ready: NO (controlled private beta only)" if items else
              "Configuration checks pass. Legal review items in docs/PRIVACY_READINESS.md still apply.")
        return 1 if items else 0
    elif a.command == "stats":
        print(Store(s.db_file).stats())
    elif a.command == "orphans":
        rows = Store(s.db_file).orphans()
        for r in rows:
            print(f"{r['id']}  created {r['created_at']}  last {r['updated_at']}  questions {r['questions']}")
        print(f"{len(rows)} orphaned conversation(s). Content is not shown here.")
    elif a.command == "adopt":
        if not a.args or not a.yes:
            sys.exit("Usage: adopt SID [SID...] --yes  (only for a person who has shown you these are theirs)")
        store = Store(s.db_file)
        secret = load_secret(s.device_secret, s.data_dir / ".device_secret")
        dev = device_hash(secret, new_token())
        n = store.adopt(a.args, dev)
        if not n:
            sys.exit("None of those ids are orphaned conversations.")
        code = new_recovery_code()
        store.set_recovery(dev, code_hash(secret, code))
        print(f"Assigned {n} conversation(s). Give this one-time recovery code to that person privately; they enter "
              f"it under 'Use a recovery code'. It is not stored and cannot be shown again:\n\n  {code}\n")
    elif a.command == "export-orphans":
        out, n = export_orphans(s)
        print(f"Encrypted export of {n} orphaned conversation(s): {out} (readable only with the backup key).")
    elif a.command == "delete-orphans":
        store = Store(s.db_file)
        ids = [str(r["id"]) for r in store.orphans()]
        if not a.yes:
            sys.exit(f"{len(ids)} orphaned conversation(s) would be permanently deleted. Re-run with --yes.")
        print(f"Deleted {store.delete_ids(ids)} orphaned conversation(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
