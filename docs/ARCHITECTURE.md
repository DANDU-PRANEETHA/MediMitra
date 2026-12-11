# Architecture

```
Browser (app/static)                         FastAPI (app/main.py)
 orb UI + AudioWorklet mic ──WAV──► POST /api/turn
 energy VAD, barge-in                  1 Hear   voice.py  Sarvam saaras:v4 STT (codemix)
 plays mp3, analyser → orb             2 Safety safety.py deterministic red flags → call card at once (AI skipped)
 cards: emergency / doctors            3 Think  agent.py  Gemini 3.5 Flash (fallback 3.1 Flash-Lite)
                                                 └─ tool find_doctors → doctors.py
                                                     Google Places searchText (or Nominatim)
                                       4 Speak  voice.py  Sarvam bulbul:v4-flash (Kavitha te / Simran en)
                                       store.py SQLite: sessions (owned by an anonymous device id) + text turns
                                       limits.py per-IP rate limits on paid endpoints
```

- One request per turn keeps the client simple; typical latency 6–10 s (STT ~1 s, Gemini ~2–4 s,
  TTS ~1–2 s, geocode/search ~1–2 s when used).
- The red-flag check runs on the **person's words only**, before the model, so a model outage can never
  hide an emergency and the model's own cautious wording can never cause a false alarm.
- A flagged turn returns without calling the voice or map services. The page shows the card, then fetches the audio
  (`/api/tts`) and nearby hospitals (`/api/doctors`) on their own; either can fail without touching the card.
- Each turn returns stage timings (`timings`) and logs them as numbers only; Sarvam calls reuse one HTTP connection.
- The page watches every question and connection: a call strip for the selected country at 12 s or on failure,
  cancel by tapping the circle, time-out at 60 s.
- Doctor ranking: `2 × Bayesian-damped rating + log10(reviews) + 1.5 × nearness`. Places beyond the radius,
  closed, or without coordinates are dropped. Radius > 50 km uses a rectangle restriction (API circle cap).
- Security: CSP (`script-src 'self'`, no inline scripts, styles and fonts only from this server), nosniff, no-referrer, Permissions-Policy limited to
  mic + geolocation, non-root container, keys only from env.
- Conversations: owned by an anonymous device id derived from an HttpOnly cookie (see below).
  `GET /api/sessions` lists that device's conversations; every session read/turn/summary/delete checks ownership.
- Voice output: an `<audio>` element unlocked on the first tap (Web Audio fallback). On iPhone the mic is released
  while the answer plays so audio is routed to the speaker.

## Identity, privacy and operations (Nov 2026)
- `app/identity.py` cookie tokens, HMAC device ids, recovery codes; `app/store.py` ownership, consent, recovery;
  `app/ledger.py` deletion ledger; `app/admin.py` backups/restore/orphans; `app/regions/` per-country emergency and crisis contacts; `app/readiness.py` release blockers;
  `app/limits.py` rate limits. Middleware in `app/main.py`: size limits, CSRF, security headers, `no-store`.
- See DATA_LIFECYCLE.md, HOSTING.md, PRIVACY_READINESS.md.
