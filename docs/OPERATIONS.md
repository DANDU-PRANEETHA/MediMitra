# Operations runbook — release hardening (29 Nov 2026)

Status: **controlled private beta**. `python -m app.admin readiness` lists what still blocks a production claim; the
server also logs each blocker at start-up and `/api/status` reports `production_ready: false` until they are fixed.
None of the steps below has been run against the live deployment's secrets or the Cloudflare account; each needs the
product owner's go-ahead.

---

## 1. Encrypted backups

**What exists:** `app/admin.py` takes a consistent SQLite snapshot in memory, encrypts it with Fernet
(AES-128-CBC + HMAC-SHA256) and writes `data/backups/medimitra-<UTC>.db.enc` (mode 600, folder 700). No plaintext copy
touches disk. Restore decrypts in memory, re-applies the deletion ledger (`data/deletions.jsonl`) so conversations
deleted after the backup stay deleted, VACUUMs, and replaces the live DB atomically.

**Key location (changed in this phase):** the key is read from `BACKUP_KEY`, otherwise from `BACKUP_KEY_FILE`
(default `~/.medimitra/backup_key`, outside the project). Backups refuse to run if the key file is inside the backup
folder. Previously the default was `data/.backup_key`, next to `data/backups/`; no key had been generated, so nothing
needed migrating.

### 1.1 Generate the key (owner, once)
```
.venv/bin/python -m app.admin genkey
```
Writes the key with mode 600 in a 700 folder, never prints it, and refuses to replace an existing key (old backups
would become unreadable).

### 1.2 Store the key securely
1. Open the key file in a text editor, copy the value into a password manager entry ("MediMitra backup key",
   creation date). Close the editor without saving elsewhere.
2. Keep a second copy with a trusted co-owner (password-manager sharing), not by email/chat.
3. **Never** put the key in the repo, `.env` committed anywhere, the backup folder, the same cloud folder as the
   backups, or a Time Machine-only location.
4. Anyone with key + backups can read every conversation in them. Treat it like a database password.

### 1.3 Back up now / on a schedule
```
.venv/bin/python -m app.admin backup     # one encrypted snapshot
.venv/bin/python -m app.admin prune      # delete backups older than BACKUP_RETENTION_DAYS (14) + expired ledger rows
```
Daily schedule (launchd, not installed): edit the paths in `deploy/com.medimitra.backup.plist`, then
```
cp deploy/com.medimitra.backup.plist ~/Library/LaunchAgents/
launchctl load ~/Library/LaunchAgents/com.medimitra.backup.plist
```
It runs `deploy/backup.sh` (backup + prune) daily. Check `data/backup.log` weekly. Off-machine copy: sync
`data/backups/*.db.enc` (ciphertext only) to separate storage; the key stays in the password manager.

### 1.4 Restore procedure
1. Stop the server (`launchctl unload ~/Library/LaunchAgents/com.medimitra.server.plist` or stop `run.sh`).
   *The tool does not yet check this itself — restoring under a running server can lose recent writes.*
2. Make sure `data/deletions.jsonl` is the current one (it is what keeps deleted conversations deleted).
3. `.venv/bin/python -m app.admin restore data/backups/<file>.db.enc --yes`
4. Start the server; `.venv/bin/python -m app.admin stats` to check counts.

### 1.5 Recovery test (monthly)
Restore into a scratch copy, never the live DB:
```
mkdir -p /tmp/mm-restore && DB_PATH=/tmp/mm-restore/test.db .venv/bin/python -m app.admin restore <file>.db.enc --yes
DB_PATH=/tmp/mm-restore/test.db .venv/bin/python -m app.admin stats && rm -rf /tmp/mm-restore
```
Automated equivalent: `tests/test_api.py::test_genkey_backup_restore_round_trip_keeps_key_apart`.

**Drill run 29 Nov 2026** (isolated copy of the live DB, throwaway key outside the project, all removed afterwards):
genkey → key mode 600 in a 700 folder, not printed · browser created a conversation + recovery code · server stopped ·
encrypted backup (mode 600, no readable text) · database files destroyed · restore · **fresh server process**: the
same browser cookie saw its conversation and consent; the recovery code restored it in a new browser; orphans stayed
hidden; a wrong key failed with a clean message. The live key has **not** been generated.

### 1.6 If the key is lost
- Existing backups are **permanently unreadable**; there is no recovery path by design.
- The live database is unaffected (it is not encrypted with this key).
- Steps: (1) take a fresh copy of the live DB state by generating a **new** key (`genkey` after moving the old key
  file away / clearing `BACKUP_KEY`), (2) run `backup` immediately, (3) delete the old unreadable `*.db.enc` files
  once the new backup is verified, (4) record the incident date. If the key may have been **exposed** (not lost),
  treat it as a potential breach: rotate as above, delete all old backups and off-site copies, and follow the
  breach procedure in `PRIVACY_READINESS.md`.

---

## 2. Stable Cloudflare named tunnel (not applied)

Requires a domain on the owner's Cloudflare account and explicit approval. The Mac arrangement is unchanged:
`cloudflared` → `http://127.0.0.1:8010` → uvicorn (`deploy/run.sh`).

1. `cloudflared tunnel login` (owner signs in in the browser).
2. `cloudflared tunnel create medimitra` → note the UUID; credentials JSON is written to `~/.cloudflared/` (mode 600;
   it is a secret — never commit it).
3. `cloudflared tunnel route dns medimitra beta.<domain>`.
4. Copy `deploy/cloudflared-config.example.yml` to `~/.cloudflared/config.yml`; fill UUID, credentials path, hostname.
   **Do not set `httpHostHeader`/`originServerName`**: the app's CSRF check compares `Origin` with the forwarded
   `Host`, which must stay the public hostname.
5. Test in the foreground: `cloudflared tunnel run medimitra`, open `https://beta.<domain>`.
6. Install as a service: `sudo cloudflared service install`; stop the quick tunnel.
7. Optional invite-only gate: Cloudflare Access (email one-time PIN) on the hostname.

**Cookie / identity compatibility (checked in code):** `run.sh` passes `--proxy-headers --forwarded-allow-ips=127.0.0.1`,
so uvicorn trusts `X-Forwarded-Proto: https` only from local cloudflared; the `mm_id` cookie is then `Secure`,
`HttpOnly`, `SameSite=Lax`, host-only, 400-day max age.

**Effects of switching from the quick tunnel to `beta.<domain>`:**

| Area | Effect | What to do |
|---|---|---|
| Anonymous browser identities | Cookies belong to a hostname. On the new hostname every browser starts as a **new** anonymous identity, once. After that the identity survives server restarts, Mac reboots and tunnel restarts (it no longer changes with each quick-tunnel URL). | Announce the switch to testers in advance. |
| Conversation history | Stays in the database unchanged; nothing is deleted or moved. A browser on the new hostname cannot see its old conversations until it uses a recovery code. Conversations of browsers that never saved a code remain stored but unreachable for that person (like the 14 orphans); the operator can see counts only. | Ask testers to create a recovery code (drawer → "Keep or move your conversations") **before** the switch. |
| Recovery codes | Keep working: they are server-side (HMAC-stored) and not tied to a hostname. Using one on the new hostname moves the history to the new browser identity and issues a new code (single use). | — |
| HTTPS | Cloudflare terminates TLS with a certificate for your domain (Universal SSL); the Mac → Cloudflare leg is the tunnel's encrypted connection; the origin stays plain HTTP on 127.0.0.1 only. Microphone and GPS need https and keep working. | Keep "Always Use HTTPS" on in Cloudflare. |
| Secure cookies | Unchanged: `Secure` is set because cloudflared sends `X-Forwarded-Proto: https`. Do **not** set `httpHostHeader`, otherwise the CSRF same-origin check fails. | Check `/api/me` → `"secure_cookie": true` on the new hostname. |
| Old quick-tunnel URL | Stops working when the quick tunnel is stopped; links shared earlier break. | Share the new URL. |

---

## 3. Gemini production configuration

**Current code:** `GEMINI_MODEL` (default `gemini-3.5-flash`) then `GEMINI_FALLBACK_MODEL`
(`gemini-3.1-flash-lite`). Each call times out after `GEMINI_TIMEOUT_S` (20 s); a whole answer — both models and up to
two doctor-search tool rounds — is cut off at `GEMINI_TURN_DEADLINE_S` (45 s). Quota errors (429) put that model on a
60-second cooldown and go to the backup; overload (503), server deadline (504), missing model (404) and client
timeouts also go to the backup. If both fail the user sees a plain message ("too many requests — try again in a
minute", "taking too long — try again", or "not responding") and voice mode keeps listening. Emergency detection and
numbers never depend on Gemini.

**Checked 29 Nov 2026 with the configured key** (one-word test prompt, no user data): both model names exist
(`models.get`). `gemini-3.5-flash` → **429 RESOURCE_EXHAUSTED** (free-tier quota used up). `gemini-3.1-flash-lite` →
answered in 4.5 s. Earlier the same day the backup model once returned **504 DEADLINE_EXCEEDED** (server-side). Fixed in
this phase: a client-side timeout used to skip the backup model; now it falls through, and the whole-answer deadline
prevents ~2-minute hangs. Tests: `tests/test_agent.py` (timeout fallback, both timing out, deadline, double quota).

**Switching to the paid tier (owner):**
1. In Google AI Studio → API keys, use a key from a Google Cloud project **with billing enabled** (or enable billing
   on the current key's project). Put it in `.env` as `GEMINI_API_KEY` (never in the repo or a chat).
2. Set `GEMINI_PAID_TIER=true`, restart (`deploy/run.sh`), run `.venv/bin/python -m app.admin readiness`.
3. Cloud Console → Billing → Budgets & alerts: a monthly budget on that project with alerts at 50 %, 90 %, 100 %.
4. Cloud Console → APIs & Services → Generative Language API → Quotas: cap requests per minute/day below what the
   budget allows; Metrics tab for usage and error rates. AI Studio's usage page shows the same per key.
5. Re-run the model check above (a one-line prompt) and one typed question in the app.
6. **Do not use real health conversations until** the data-processing review below is complete.

| Need | Where | Status |
|---|---|---|
| Paid tier | Google AI Studio / Cloud project with billing on the key's project; then set `GEMINI_PAID_TIER=true` (operator attestation — the app cannot detect billing) | **Not done** |
| Usage monitoring | Cloud Console → APIs & Services → Generative Language API → Metrics/Quotas; AI Studio usage page | Owner |
| Budget alerts | Cloud Billing → Budgets & alerts on the project (e.g. 50/90/100 % emails) | Owner |
| Request limits | App: per-IP limits (turn 60/10 min), 4 concurrent turns, 200 questions/conversation, TTS ≤ 600 chars. Provider: set per-minute quota caps in Cloud Console below the budget | App done; provider caps owner |
| Model fallback | `GEMINI_FALLBACK_MODEL` | Done |
| Graceful exhaustion | AgentError → friendly message; emergencies unaffected | Done (consider a cheaper second key/project as a third fallback only after the paid tier) |

**Not a privacy approval.** The paid tier changes Google's use of content (not used for product improvement; kept a
limited time for abuse monitoring; may be processed in any country). Before real users the owner still needs:
accepted Google Cloud data-processing terms for the project, a record of the processing location, a transfer
assessment (India/UK/EU users), confirmation that health-related text is permitted under the terms and any
prohibited-use policy, a sub-processor list in the privacy notice, and the same review for Sarvam AI (its DPA is not
signed). Track these in `PRIVACY_READINESS.md` §7.

---

## 4. Security-log retention policy (proposal for owner + legal review)

**What is logged today** (uvicorn stderr → `data/server.log` under launchd): start-up/readiness warnings, provider
failures (model name and error, no user text), rate-limit hits (`bucket` + 10-character one-way IP tag), voice
errors. **Access logs are off** (`--no-access-log`); no transcripts, replies, recovery codes, tokens or cookies are
logged.

Proposed policy:
1. **Content:** never log request bodies, transcripts, replies, audio, codes, tokens, cookies or raw IPs. Keep the
   one-way IP tag.
2. **Retention:** rotate weekly and delete after **90 days** by default. *Legal review:* if DPDP Rule 6(1)(e) applies to
   MediMitra once in force (~13 May 2027), security logs "for enabling the detection of unauthorised access" may need
   to be kept for one year — that requirement concerns logs, not conversation content.
3. **Access:** file mode 600 in a 700 folder owned by the service user; only the operator reads it; no syncing to
   personal cloud folders.
4. **Not implemented yet:** automatic rotation (use `newsyslog` on macOS with a 600-mode rule) — owner decision on the
   period first.

**DPDP Rules 2025 provisions reviewed** (text of G.S.R. 846(E), as summarised in `PRIVACY_READINESS.md` §2): Rule 1
commencement — Rules 3, 5–16, 22, 23 from ~13 May 2027; Rule 6(1)(e) — one-year retention of logs and personal data
*for detecting and investigating unauthorised access*; Rule 8(3) — one-year minimum retention tied to the Seventh
Schedule purposes (State uses and Significant-Data-Fiduciary assessment). This review does **not** read either rule as
requiring every health conversation to be kept for a year, and the app does **not** implement any deletion exception.
Whether either rule overrides a user's erasure request is listed for qualified legal review.

---

## 5. Consent event ledger (implemented)

Table `consent_events(id, device_id, event, notice_version, at)`; events `notice_presented` (once per browser and
notice version, when the page shows the notice), `consent_given`, `consent_withdrawn`. `device_id` is the HMAC
pseudonym, never conversation text, IP or cookie. The `consents` table still holds the *current* consent.

- **Default (`CONSENT_AUDIT_AFTER_WITHDRAWAL=false`) — matches today's notice:** on withdrawal the browser's events are
  erased with everything else and only an anonymous `consent_withdrawn` row (version + time, no id) is added.
- **Option (`=true`)** keeps the pseudonymous trail after withdrawal as proof of consent (DPDP s.6(10), GDPR Art. 7(1)).
  This is a retention exception: enable only after legal review **and** after updating the notice text and
  `NOTICE_VERSION`.
- `notice_presented` rows of visitors who never consented are removed after `UNCONSENTED_EVENT_DAYS` (30) by
  `admin prune`.

---

## 6. Privacy / grievance contact

`GRIEVANCE_CONTACT` (env var). No address has been invented. While it is empty the notice says the contact has not
been published, `/api/status` reports `privacy_contact_set: false` and `production_ready: false`, and the server logs a
blocker at start-up.

Where it must appear before launch (status today in brackets):

**In the app**
1. Full privacy notice dialog — "Contact for questions or complaints" (`#notice-contact`) [wired to the variable;
   shows a "not published yet" sentence while empty].
2. Consent screen (first visit and after a notice change) — links to the full notice [no direct contact line; add one
   if legal review asks].
3. Conversations drawer → "Delete" / withdraw-consent area — whom to contact if deletion fails [not shown].
4. Recovery-code area — whom to contact about lost access [not shown].
5. Error message when deletion or consent withdrawal fails [generic text only].
6. Footer "Privacy" link — opens the notice (covered by 1).

**Documents and outside the app**
7. `README.md` (public repo/landing text) and any website privacy policy page.
8. `docs/PRIVACY_READINESS.md` §2 (DPDP grievance officer / how to complain to the Data Protection Board) and §3–§5
   (UK/EU controller contact, DPO if appointed, Article 27 representatives, US state-law contact).
9. Replies to access, correction, erasure or portability requests.
10. Breach notices to users and to regulators.
11. Processor / data-processing agreements (Sarvam, Google, Cloudflare) — controller contact.
12. App-store or directory listings if MediMitra is ever listed.

The variable stays empty until the owner supplies a real, consenting contact; `production_ready` stays `false` until
then (tested: `tests/test_api.py::test_not_production_ready_without_privacy_contact`).

---

## 7. Historical data

- **`data/smoke.db`:** created on 29 Nov 2026 01:50–01:54 UTC by an engineering smoke-test script
  (`TestClient(create_app(Settings(db_path="data/smoke.db")))`) — 3 sessions, 17 turns of fixed synthetic test
  prompts; no genuine user data. Old schema (no owner column), so the app never reads it. Not in git (`data/`,
  `*.db` ignored), not in the Docker image (`.dockerignore`), not backed up (backups read only `DB_PATH`), and now
  excluded from Vercel CLI uploads (`.vercelignore`). Mode changed 644 → 600. **Safe to delete; awaiting approval.**
- **14 orphaned sessions** (created before browser identities): hidden from every visitor (all queries filter by
  owner; tested). Owner decision process:
  1. `.venv/bin/python -m app.admin export-orphans` → `data/exports/orphans-<UTC>.json.enc` (encrypted with the backup
     key, mode 600; requires the key from §1.1).
  2. Decide per conversation: **adopt** (`admin adopt SID --yes` → one-time recovery code given privately to a person
     who proves the conversation is theirs), **keep hidden**, or **delete** (`admin delete-orphans --yes`, recorded in
     the deletion ledger).
  3. Delete the export file after the decision.

---

## 8. Languages

Shown in the app only when speech-to-text, the AI answer and the spoken voice were each tested: Telugu, Hindi,
Tenglish (supported); English (partial — recognition handles global accents, but the only voice is Indian-English).
Other Sarvam languages are listed as "not enabled"; Urdu and non-Indian languages as unsupported.

Priority:
1. **English voice quality:** add a second TTS provider for UK/US-accent English behind the existing voice interface
   (candidate providers to evaluate for quality, latency, price and data terms). Not implemented.
2. Telugu, 3. Hindi: keep regression prompts per language (safety phrases, emergency text, doctor search).
4. Next languages by demand among Sarvam-supported ones (e.g. Tamil, Kannada): each needs safety-phrase translation,
   a native-speaker review, and an independent STT / answer / TTS test before it is switched on.
