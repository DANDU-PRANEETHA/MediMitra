# Decisions

1. **New lean app instead of extending either codebase.** The original MediMitra backend (clinic workflow,
   MFA, audit chain) is strong but heavy and had no real voice; the co-founder app had real voice and good
   ideas but safety checks ran on AI output without negation (false alarms), plus simulated booking/cost
   features. This app keeps the best of both: real Sarvam voice + Gemini (co-founder), teach-back and
   strict safety rules (original), and adds the orb UI and doctor finder.
2. **Dropped**: simulated booking, cost estimates, companion features — not real, would not survive judging.
3. **Gemini 3.5 Flash** (~2 s) over 3.8 Flash (very slow in testing); 3.1 Flash-Lite as automatic fallback.
4. **Manual tool calling** (one `find_doctors` tool, ≤2 rounds) for control and testability.
5. **Google Places (New) for "top doctors"**; OpenStreetMap fallback is labelled "limited data" and the
   model is told never to say "top-rated" without ratings.
6. **Request/response voice** (not streaming) — simplest reliable path for the deadline; streaming is a
   later latency upgrade.
7. **Kavitha (bulbul:v4-flash) at 1.0 pace**, chosen by the team.
