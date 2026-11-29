# Architecture

```
Browser (app/static)                         FastAPI (app/main.py)
 orb UI + AudioWorklet mic ──WAV──► POST /api/turn
 energy VAD, barge-in                  1 Hear   voice.py  Sarvam saaras:v4 STT (codemix)
 plays mp3, analyser → orb             2 Safety safety.py deterministic red flags → 108 card (AI skipped)
 cards: emergency / doctors            3 Think  agent.py  Gemini 3.5 Flash (fallback 3.1 Flash-Lite)
                                                 └─ tool find_doctors → doctors.py
                                                     Google Places searchText (or Nominatim)
                                       4 Speak  voice.py  Sarvam bulbul:v4-flash (Kavitha te / Simran en)
                                       store.py SQLite: sessions + text turns (no audio)
```

- One request per turn keeps the client simple; typical latency 6–10 s (STT ~1 s, Gemini ~2–4 s,
  TTS ~1–2 s, geocode/search ~1–2 s when used).
- The red-flag check runs on the **person's words only**, before the model, so a model outage can never
  hide an emergency and the model's own cautious wording can never cause a false alarm.
- Doctor ranking: `2 × Bayesian-damped rating + log10(reviews) + 1.5 × nearness`. Places beyond the radius,
  closed, or without coordinates are dropped. Radius > 50 km uses a rectangle restriction (API circle cap).
- Security: CSP (`script-src 'self'`, no inline scripts), nosniff, no-referrer, Permissions-Policy limited to
  mic + geolocation, non-root container, keys only from env.
