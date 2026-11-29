# Hosting: Mac + Cloudflare Tunnel (controlled private beta)

This is a **development / controlled private-beta** deployment. It has not been independently security-tested and
is not a production medical service.

## How it runs
```
browser --https--> Cloudflare --tunnel--> cloudflared (this Mac) --http--> uvicorn 127.0.0.1:8010
```
- `deploy/run.sh`: uvicorn bound to **127.0.0.1 only**, `--proxy-headers --forwarded-allow-ips=127.0.0.1` (trust
  `X-Forwarded-*` only from local cloudflared, so the cookie is `Secure` over https and rate limits see the client
  IP), one worker, `caffeinate -i -s` so the Mac does not idle-sleep while serving.
- One worker is required: rate limits, the turn semaphore and the per-browser busy flag are in memory.

## Current state
- **Quick tunnel** (`cloudflared tunnel --url ...`): random `*.trycloudflare.com` hostname that changes on every
  restart. Because cookies are per hostname, **every hostname change disconnects all browsers** from their
  conversations (recovery codes still work). Cloudflare documents quick tunnels as for testing only.

## Recommended: named tunnel with a stable hostname (needs your approval and Cloudflare account)
Not done: it needs a domain on Cloudflare and your login. Steps when approved:
1. `cloudflared tunnel login` (browser sign-in), `cloudflared tunnel create medimitra`
2. `cloudflared tunnel route dns medimitra beta.<your-domain>`
3. Copy `deploy/cloudflared-config.example.yml` to `~/.cloudflared/config.yml`, fill in the UUID and hostname.
4. `sudo cloudflared service install` (starts at boot).
Optionally put Cloudflare Access (email one-time PIN) in front for an invite-only beta.

## Reliability checklist (Mac)
| Risk | Mitigation |
|---|---|
| Sleep | `caffeinate` in run.sh; also System Settings → Battery → "Prevent automatic sleeping when the display is off" on power adapter. Lid closed without external display still sleeps. |
| Crash / reboot | launchd example `deploy/com.medimitra.server.plist` (`KeepAlive`, `RunAtLoad`); not installed. |
| Tunnel drop | cloudflared reconnects itself; as a launchd/system service it restarts. Quick tunnels get a new hostname. |
| SQLite | WAL mode, 10 s busy timeout, single process. Keep on the internal disk (not iCloud/Dropbox-synced folders). |
| Backups | Daily encrypted backup + prune (`deploy/backup.sh`); key kept outside the project (`~/.medimitra/backup_key` + password manager); test a restore monthly. Full runbook: `OPERATIONS.md`. |
| Disk/FileVault | Keep FileVault on; exclude `data/` from Time Machine or accept that snapshots outlive deletions. |

## Exposure and abuse controls (in the app)
- Only `/`, `/static/*`, `/healthz` and `/api/*` exist; OpenAPI/docs are disabled.
- CSRF: every non-GET `/api/*` call needs `X-MediMitra: 1` and, if an `Origin` header is sent, the same origin;
  cookie `SameSite=Lax`, `HttpOnly`, `Secure` on https.
- Size limits before the body is read: 1.2 MB + 64 KB for `/api/turn`, 64 KB elsewhere; WAV longer than 35 s rejected.
- Spend: per-IP sliding-window limits (turn 60/10 min, session 30, doctors 40, summary 20, TTS 20, recover 5/10 min,
  recovery-code 10/hour); max 4 concurrent AI turns server-wide (others wait 20 s then 503); one turn at a time per
  browser; 200 questions per conversation; TTS text ≤ 600 chars.
- Abuse monitoring: rate-limit hits are logged with a one-way IP tag, never with transcripts.
- Still recommended: provider-side budget caps/alerts on the Gemini and Sarvam consoles (cannot be set from code).
