#!/bin/zsh
# Start MediMitra on this Mac (private beta). Keeps the Mac awake while the server runs.
# Cloudflare Tunnel connects to 127.0.0.1:8010; the app is never exposed on the LAN.
# --proxy-headers + --forwarded-allow-ips=127.0.0.1: trust X-Forwarded-Proto/For only from cloudflared on this Mac,
# so the cookie gets the Secure flag over https and rate limits see the real client IP.
# --no-access-log: access logs would store raw client IPs and conversation ids; the app logs only hashed IP tags.
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077  # database, WAL, secrets and logs readable only by this user
chmod 700 data 2>/dev/null || true
exec /usr/bin/caffeinate -i -s .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8010 \
  --proxy-headers --forwarded-allow-ips=127.0.0.1 --no-access-log --workers 1 --timeout-keep-alive 10 --limit-concurrency 64
