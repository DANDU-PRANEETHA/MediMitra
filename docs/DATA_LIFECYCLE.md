# Data lifecycle

## What is stored (data/medimitra_voice.db, SQLite, WAL mode)
| Data | Where | Kept |
|---|---|---|
| Question and answer **text**, language, title, timestamps | `sessions`, `turns` | Until the person deletes it. **No automatic expiry.** |
| Owner of a conversation | `sessions.device_id` = HMAC-SHA256(server secret, cookie token) | With the conversation |
| Recovery code | `recovery_codes.code_hash` = HMAC of the code; plaintext never stored or logged | Until used, replaced, or "delete everything" |
| Consent | `consents` (identity hash, notice version, time) | Until withdrawn ("delete everything") |
| Deleted conversation ids | `data/deletions.jsonl`: SHA-256 of the id + time, no content | Backup retention + 30 days |
| Audio | **Not stored.** Read into memory, sent to Sarvam, discarded. Never written to disk (limit 1.2 MB keeps uploads in memory). | — |
| Location | Not stored. Typed town / GPS sent per request to OpenStreetMap or Google; the town is kept only in the browser's localStorage. | — |
| Server logs | Operational only: errors, rate-limit hits with a 10-char one-way IP tag. No transcripts, replies, codes or tokens. | Until the operator rotates `data/server.log` |

## Deletion
- **One conversation / all conversations / delete everything & withdraw consent**: one SQLite transaction; turns are
  removed by `ON DELETE CASCADE`. `PRAGMA secure_delete=ON` overwrites freed pages, then `wal_checkpoint(TRUNCATE)`
  folds and empties the WAL. Verified by a test that searches the database and WAL bytes for the deleted text.
- The id hash is appended (fsync) to the **deletion ledger**. `python -m app.admin restore` re-applies the ledger
  before the restored database goes live, so a backup restore cannot resurrect deleted conversations (tested).
- **Not claimed:** forensic erasure. SSD wear-levelling, file-system snapshots (Time Machine, APFS snapshots) and
  encrypted backups made before the deletion can still contain the data until they expire. Exclude `data/` from
  Time Machine (`tmutil addexclusion -p data`) and keep FileVault on.

## Backups
- `python -m app.admin backup`: SQLite online backup into memory, encrypted with Fernet (AES-128-CBC + HMAC), written
  once as `data/backups/medimitra-<UTC>.db.enc` (mode 600). No plaintext copy touches the disk.
- Retention: **14 days** (`BACKUP_RETENTION_DAYS`); `prune` deletes older backups and ledger entries older than
  retention + 30 days. Schedule `deploy/backup.sh` daily (example launchd plist in `deploy/`; not installed).
- Key: `BACKUP_KEY`, or the file `BACKUP_KEY_FILE` (default `~/.medimitra/backup_key`, mode 600, outside the project;
  backups refuse a key inside the backup folder). Keep a copy in a password manager. The key and the backups are on
  the same Mac, so this protects copies of the backup folder, not theft of the whole Mac (FileVault covers that).
  Full procedure: `OPERATIONS.md` §1.
- Restore: stop the server, `python -m app.admin restore FILE --yes`, start the server.

## Identity loss
If the cookie is lost (cleared site data, other browser/device, hostname change, 400-day cookie expiry without a
visit, or a lost `data/.device_secret`), the conversations stay on the server but nobody can open them, unless the
person kept a recovery code. They are not auto-deleted (no expiry decision was made). The operator can list them with
`python -m app.admin orphans` and delete them with `delete-orphans --yes`.

## Historical (pre-identity) conversations
Conversations created before this release have an old browser-visible id or none. On upgrade they are **kept**,
treated as orphans, and **never shown** to any visitor. Operator options: `orphans` (ids, dates, counts; no content),
`adopt SID… --yes` (only for a person who proves they are theirs; prints a one-time recovery code), or
`delete-orphans --yes`. 14 such conversations exist on the current server (`admin stats`).
