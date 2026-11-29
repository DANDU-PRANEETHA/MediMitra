# MediMitra Voice

A voice health companion for Telugu, English, Tenglish and Hindi speakers. Tap the orb, ask any health doubt
out loud, and MediMitra answers in your language and voice, finds nearby doctors on request, and catches
emergencies before the AI is even asked.

**Not a doctor.** It explains, guides and points to care; it never diagnoses or changes prescriptions.

**Status: controlled private beta.** Not a production medical service and not declared compliant with any
data-protection law. `python -m app.admin readiness` lists what still blocks production use
(see [docs/STATUS.md](docs/STATUS.md) and [docs/OPERATIONS.md](docs/OPERATIONS.md)).

## What it does
- **Hands-free voice loop**: browser mic → voice activity detection → Sarvam `saaras:v4` speech-to-text →
  Gemini answer (2–4 spoken sentences) → Sarvam `bulbul:v4-flash` voice (Kavitha) → auto-listens again.
  Interrupt by tapping the orb while it speaks.
- **Any health doubt**: symptoms, home care, warning signs, which specialist, medicine instructions explained
  with teach-back ("tell me how you will take it").
- **Find doctors**: say "suggest a skin doctor near Guntur" → top doctors within 10/25/50/100 km, ranked by
  rating × review volume × distance (Google Places), with call and directions buttons. Falls back to
  OpenStreetMap without a Maps key.
- **Safety first**: deterministic red-flag check on the person's own words (English, Telugu, Hindi,
  romanised; negation-aware, so "no chest pain" does not fire). Emergencies get the person's country's number
  instantly, before and without the AI: India 112 (crisis: Tele-MANAS 14416), UK 999 (NHS 111, Samaritans 116 123),
  US 911 (988 Lifeline). Other countries are told to call their local emergency number — numbers are never guessed.
  Every number carries its official source and verification date (`app/regions/`).
- **Doctor summary**: one tap builds a structured summary of what the person said, to show or print.
- **Privacy**: no registration; an anonymous HttpOnly cookie identity; audio is never stored; conversations are kept
  until the person deletes them (one, all, or everything with consent withdrawal); optional recovery codes;
  encrypted backups that cannot bring deleted conversations back. Details: [docs/DATA_LIFECYCLE.md](docs/DATA_LIFECYCLE.md).

## Run
```bash
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.lock   # exact tested versions
# (requirements.txt lists only the direct dependencies)
cp .env.example .env   # add keys
.venv/bin/uvicorn app.main:app --port 8010
```
Open http://127.0.0.1:8010. Or `docker compose up --build` → http://localhost:8080 (set `HOST_PORT` in `.env` if port `8080` is in use).

The app starts with **no keys**: emergencies still work; other answers show a polite "not available".

| Variable | Needed for |
|---|---|
| `SARVAM_API_KEY` | speech-to-text and voice |
| `GEMINI_API_KEY` | answers and doctor summary |
| `GOOGLE_MAPS_API_KEY` | ratings-ranked doctors (Places API New + Geocoding); optional |
| `GRIEVANCE_CONTACT` | privacy/complaints contact shown in the notice; required before production |
| `GEMINI_PAID_TIER` | operator confirmation of a billed Gemini project; required before real users |

All settings, with comments: [.env.example](.env.example). Mac + Cloudflare Tunnel hosting: [docs/HOSTING.md](docs/HOSTING.md).

Phones only allow the microphone on **HTTPS** (or localhost), so deploy behind TLS for mobile use.
Add `?debug=1` to the URL to see live microphone levels while listening (useful to tune on a new device).

## Test
```bash
.venv/bin/python -m pytest -q && .venv/bin/ruff check app tests
```
All tests run offline with mocked providers.
