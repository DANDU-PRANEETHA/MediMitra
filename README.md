# MediMitra Voice

A voice health companion for Telugu, English, Tenglish and Hindi speakers. Tap the orb, ask any health doubt
out loud, and MediMitra answers in your language and voice, finds nearby doctors on request, and catches
emergencies before the AI is even asked.

**Not a doctor.** It explains, guides and points to care; it never diagnoses or changes prescriptions.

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
  romanised; negation-aware, so "no chest pain" does not fire). Emergencies get a 108/112 card instantly.
  Self-harm gets 112 + Tele MANAS 14416.
- **Doctor summary**: one tap builds a structured summary of what the person said, to show or print.
- **Privacy**: audio is never stored; text history can be deleted from the conversation drawer.

## Run
```bash
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env   # add keys
.venv/bin/uvicorn app.main:app --port 8010
```
Open http://127.0.0.1:8010. Or `docker compose up --build` → http://localhost:8080.

The app starts with **no keys**: emergencies still work; other answers show a polite "not available".

| Variable | Needed for |
|---|---|
| `SARVAM_API_KEY` | speech-to-text and voice |
| `GEMINI_API_KEY` | answers and doctor summary |
| `GOOGLE_MAPS_API_KEY` | ratings-ranked doctors (Places API New + Geocoding); optional |

Phones only allow the microphone on **HTTPS** (or localhost), so deploy behind TLS for mobile use.

## Test
```bash
.venv/bin/python -m pytest -q && .venv/bin/ruff check app tests
```
