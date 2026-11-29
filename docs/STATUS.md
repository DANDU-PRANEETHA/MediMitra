# Status (29 Nov 2026)

## Done and verified
- Voice loop in the browser with a real Telugu clip: transcript → Telugu answer spoken → auto re-listen.
- Text mode; doctor finder near Vijayawada (OSM fallback) with cards; emergency card (Telugu and English);
  doctor summary dialog; mobile layout (375 px).
- 35 automated tests (safety, doctor ranking/parsing, agent tool loop, API with zero keys); ruff clean.
- Docker image builds and boots with zero keys; emergency path works inside the container.

## Pending
- `GOOGLE_MAPS_API_KEY` (needs a Google Cloud project with billing) for rating-ranked doctors.
- HTTPS deployment so phones can use the microphone.
- Telugu wording review by a Telugu-speaking clinician.

## Assumptions / limitations
- Not a medical device; answers are general guidance. Red-flag list is rule-based and not exhaustive.
- Gemini API data terms depend on the key's tier (free tier may use data to improve products).
- No user accounts; a session id in the browser is the only handle to a conversation.
