# Status (29 Nov 2026) — controlled private beta on a development Mac

## Emergency-path fixes (6 Dec 2026, branch `fix/emergency-path`, not deployed)
- Red-flag matching: more wordings and spellings; negation must sit next to the phrase ("na" no longer negates).
- Typed emergencies pass the rate limit, question cap and queue; a failed save or voice error no longer hides a reply.
- AI, voice, limit and busy errors add "if this is urgent, call <number>"; map outages no longer crash.
- Importing the app no longer opens a database, so tests do not touch `data/`.
- The emergency card is sent as soon as the rules flag; the page then fetches the voice and nearby hospitals.
- A slow (12 s) or failed request shows a call strip for the person's country; a tap on the circle cancels a slow one,
  and 60 s ends it. A typed question skips the greeting audio. A typed emergency is answered even while an earlier
  question is still pending.
- The page and scripts are now revalidated on every load, so a cached old script cannot meet the new server.
- 184 automated tests pass; ruff clean. The page was checked by hand in one desktop browser (and a phone-sized
  window) with fake providers. No live provider, microphone or phone testing; no automated browser tests; pip-audit
  not re-run.
- Speed groundwork (11 Dec 2026): Sarvam calls share one connection (no new handshake per call); every turn returns
  `timings` (`stt_ms`, `llm_ms`, `tts_ms`, `total_ms`) and logs the same numbers, never any content; after 5 s the
  page says "Still thinking… one moment". No real-provider measurement yet, so no claim about how much this saves.
- Interface polish (11 Dec 2026, CSS and a few lines of script, no new libraries): new words fade in, later cards
  enter slightly after the first (the emergency card never waits), controls give press feedback, the orb eases
  smaller when cards open. All of it is switched off under "reduce motion".
- **Limits:** after a cancel or time-out the server finishes the abandoned question (it may appear in history, and the
  next non-emergency question can be told to wait). Spoken emergencies still wait for speech-to-text. Emergency voice
  counts against the voice rate limit; over it, text only. If the page itself cannot load, there is no strip.
- Fonts (11 Dec 2026): Plus Jakarta Sans and Noto Sans Telugu are served from `app/static/fonts/` (about 170 KB,
  SIL OFL 1.1, source and checksums in its README). A visit no longer contacts Google, and the security policy no
  longer allows Google font hosts. Hindi (Devanagari) is not bundled and uses the device font, as before.
- Redesign (11 Dec 2026, CSS and markup only, no new libraries or video): teal palette (contrast checked: white on teal
  5.5:1, accent text 7.6:1) with red kept for emergencies, calls and errors; orb with a liquid outline, a Siri-style
  edge light that follows the voice level, voice bars and a live status dot; frosted-glass cards and dock; place rows
  with rating chips. Emergency state turns the edge and orb red and stays steady.
- Interaction pass (11 Dec 2026): staged page entrance, dialogs scale in over a blurred page, the drawer slides in,
  toasts rise, fetching cards shimmer, the orb leans toward the pointer on desktop, a short vibration marks listening
  and emergencies on phones, header shadow appears on scroll, every control now has a 40 px touch area.
- **Open:** reduce-motion behaviour was not emulated in the browser (only the CSS was read); clinical and
  native-speaker review of phrases and wording (including the new strip); emergency audio
  clips; remaining items in BETA_ROADMAP.md.

## Owner setup and pre-release checks (latest)
- Backup/restore drill on an isolated copy with a throwaway key: backup, destroy, restore, fresh server process;
  same browser and recovery code recovered their conversation. Live backup key not generated (owner action).
- Gemini: both configured models exist; primary on free-tier quota (429), backup answers. Client timeouts now fall
  through to the backup model; each answer is bounded by `GEMINI_TURN_DEADLINE_S` (45 s).
- Runbook (`OPERATIONS.md`): paid-tier switch, budgets, quotas; named-tunnel effects on identities, history,
  recovery codes, HTTPS and cookies; full list of places for the privacy contact.
- `.gitignore` covers key, export and backup file names; secret scan of all commit candidates and history clean.
- 91 automated tests; ruff clean; pip-audit 0 advisories.

## Global correction (latest)
- Country configuration in `app/regions/` (India, United Kingdom, United States, international fallback); every
  contact has country, kind, number, purpose, scope, official source and verification date.
- Emergency replies, crisis lines, AI prompt context, footer and consent screen all come from the person's country;
  unknown countries get "call your local emergency number" and never a guessed number.
- Worldwide geocoding (OpenStreetMap / Google) with India PIN, UK postcode and US ZIP detection, reverse geocoding
  for GPS, and four distinct states: detected, entered, not found, no verified numbers for that country.
- Provider language map in `app/languages.py`; UI offers only languages tested end to end.
- Hardening: DB/secret files 0600 and data/ 0700, no uvicorn access log (it held raw IPs), consent rate limit,
  race-free one-turn-per-browser check, clean errors for a missing/invalid backup key.
- Automated tests (all offline / mocked providers) + live checks recorded in the final report.


## Product decisions implemented (this release)
- Anonymous identity in an HttpOnly/SameSite=Lax/Secure cookie; DB holds only an HMAC; CSRF header + Origin check.
- Multiple conversations per browser; rename, delete one, delete all, delete everything & withdraw consent.
- No automatic expiry; deletion ledger, secure_delete, WAL truncation; encrypted backups (14 days) and restore that
  cannot resurrect deletions; operator CLI `python -m app.admin`.
- Optional single-use, rotating recovery codes; identity-loss warning in the drawer.
- Consent notice (versioned) + full privacy notice; 112 always visible without consent or AI.
- India emergency: 112 (MHA ERSS) and Tele-MANAS 14416 / 1800-89-14416 (now in `app/regions/india.py`); no 108/102.
- India locations: 6-digit PIN codes, India-only geocodes, Indian short addresses; listings note for hospitals.
- Limits: body size, 35 s audio, 4 concurrent AI turns, one turn per browser, new recover/recovery buckets.
- Hosting scripts in `deploy/` (run with caffeinate and trusted proxy headers; launchd and named-tunnel examples).
- Docs: DATA_LIFECYCLE.md, HOSTING.md, PRIVACY_READINESS.md.


## Done and verified
- Voice loop in the browser with a real Telugu clip: transcript → Telugu answer spoken → auto re-listen.
- Text mode; doctor finder with cards; emergency card (Telugu and English); doctor summary; mobile layout.
- Docker image builds and boots with zero keys; emergency path works inside the container.
- Fixes from the technical discovery (verified in the browser and/or by tests):
  - **"Didn't hear anything"**: silence no longer ends the conversation. After 10 s it says "Still listening… take
    your time"; only after 45 s it pauses politely. Lower, adaptive speech threshold; short dips between syllables
    no longer reset speech detection. A watchdog reports a microphone that stops sending audio. `?debug=1` shows
    live mic levels for tuning on a device.
  - **Voice not speaking**: answers play through a media element unlocked on the first tap (not muted by the iPhone
    silent switch), with Web Audio as fallback; the mic is released during playback on iPhone so sound uses the
    speaker; "interrupted" audio state is resumed. If speech fails, the server logs it and the UI says
    "Voice is unavailable right now" instead of staying silent.
  - **Conversation history** (superseded by the cookie identity above): each browser gets an anonymous device id; conversations belong to it, survive page
    refresh and "New chat", and are listed in the drawer (open, continue, delete). Other browsers cannot read them.
  - **Location**: a dialog with "Use my current location" or a typed town (sent as `place`), and specific messages
    for blocked / unavailable / timed-out / non-https.
  - **Radius**: moved from the dock into the doctor card ("Search within 25 km"); changing it re-runs the search.
  - **Language dropdown**: explicit option colours (now part of the white + red theme).
  - **Scrollbars**: the scroll area spans the full width (scrollbar at the window edge), thin and dark.
  - **Abuse protection**: per-IP rate limits on paid endpoints; `/api/tts` limited to 600 characters.
  - **Gemini quota**: when one model's quota is used up the backup model is used, and the exhausted model is
    skipped for a minute.

## Release hardening (29 Nov 2026)
- Dependencies: FastAPI 0.115.6 → 0.165.0, Starlette 0.41.3 → 1.10.0, python-multipart 0.0.20 → 0.0.34,
  pytest 8.3.4 → 9.0.3. pip-audit: 14 advisories before, 0 after (`requirements.lock` holds the full pinned set).
- API bodies must declare a valid Content-Length (chunked or negative lengths refused before parsing).
- Consent event ledger (presented / given / withdrawn, no content); retention after withdrawal behind a setting, off.
- `python -m app.admin readiness`, start-up blocker warnings, `production_ready` in `/api/status`.
- Backup key moved outside the project; backups refuse a key inside the backup folder; `export-orphans` (encrypted).
- White + red theme with the animated red orb (CSS only; `orbError()` visual hook in app.js).
- Runbooks: `docs/OPERATIONS.md` (backups, named tunnel, Gemini production, log retention, contact, data, languages).

## Pending
- Generate the live backup key (`python -m app.admin genkey`), store it off the Mac, schedule backups.
- Delete `data/smoke.db` (synthetic test data; awaiting approval).
- Rate limits are per IP: people behind one mobile carrier NAT share a budget.
- EU and other countries: add a region module only after verifying numbers on official sources.
- Named Cloudflare tunnel with a stable hostname (needs owner approval + Cloudflare account); quick-tunnel hostname
  changes disconnect all browsers.
- Fill `GRIEVANCE_CONTACT`; Telugu/Hindi versions of the privacy notice; legal review items in PRIVACY_READINESS.md.
- Use a **paid** Gemini key before real users (unpaid-tier content may be used by Google and seen by reviewers).
- Install the launchd jobs and run `python -m app.admin genkey` + a first backup (not done: changes the Mac's setup).
- Decide what to do with the 14 orphaned pre-identity conversations (`python -m app.admin orphans`).
- Test on a real iPhone and Android phone (playback route, mic levels with `?debug=1`).
- The Gemini key in use has hit its free-tier quota for `gemini-3.5-flash`; answers currently come from the
  backup model (slower). A paid or separate key is needed for the demo.
- `GOOGLE_MAPS_API_KEY` for rating-ranked doctors; permanent HTTPS hosting; Telugu wording review.
- No frontend unit/e2e test suite yet (verified manually in the browser with the fake-mic hook).

## Assumptions / limitations
- Not a medical device; red-flag list is rule-based and not exhaustive.
- Conversations are tied to a browser profile + website hostname, not a person or device: clearing site data,
  another browser/device, a hostname change or a 400-day absence loses access unless a recovery code was saved.
- Backups and file-system snapshots may hold deleted data until they expire; no forensic deletion is claimed.
- Rate limits are in memory, per server process.
- Voice choice (11 Dec 2026): Telugu default is Pooja (conversation style); header Female / Male switch (Tarun, narration style). Tested offline (12 tests) and the header layout at 375 px. Not yet heard in the app with a real Sarvam call from the switch; not committed.
- Safety detector (11 Dec 2026, audit step 1): added stroke-in-plain-words, sudden severe headache, sick baby, choking, drowning, severe burn or electric shock, low sugar with confusion, tablet overdose by count, more self-harm wordings, Telugu/Hindi snake bite, fainting and convulsions; poison ivy and "what is a seizure" no longer alarm. 229 tests pass. Not committed. See `docs/AUDIT_AND_PLAN.md`.
- Audit steps 2 and 4 part (11 Dec 2026): labelled safety sentences and report (`python -m tests.safety_report`); holdout showed a phrase list generalises poorly (23% on unseen sentences), so a second safety layer is proposed (design first). Hospital-search outage no longer crashes a turn; unexpected errors now return guidance with the emergency number; coordinates no longer sent to Gemini in the prompt (notice wording still pending). 238 tests pass. Not committed.

- Second safety layer (audit step 2b, 11 Dec 2026): model urgency line, check of the answer, card stays for about three exchanges, off switch `SAFETY_SECOND_LAYER`. Add-only. 260 tests pass offline; real-model behaviour not yet measured. Not committed.
- Government-sourced danger signs (audit step 2c, 11 Dec 2026): 61 sentences from two NHSRC / F-IMNCI lists; first run 43%, now 100% on that set, 21 look-alikes unalarmed. 356 tests pass. Not clinician reviewed. Not committed.
- Quick emergency check (audit step 2d, 11 Dec 2026): button plus four yes/no questions, works without mic or model, wording in `app/static/quickcheck.json`. 362 tests pass; browser-checked on desktop and 375 px. Not tried on a real phone; lines not clinician reviewed. Not committed.
- Phone check (11 Dec 2026): the owner opened a keyless copy of the app over Wi-Fi on a phone and reported that the consent page, Emergency check, call button and typed emergency card worked. Reported by the owner, not recorded as a test. Microphone not tried (needs HTTPS); real-call and screen-reader tests still open.
- Code review of the branch (11 Dec 2026): nine small bugs fixed with tests (ordinary sentences such as drowning in work, passed out of college, vaccine shot, runny nose, a limp no longer raise a card; a reminder after a crisis keeps the helplines; Telugu 'do not rush' no longer counts as an order; error responses carry security headers; a LEVEL-only model reply no longer errors). 381 tests pass. Not measured: real Gemini behaviour.
- Real Gemini measurement of the LEVEL line (12 Dec 2026, owner approved, 200 calls, one sentence per call, my synthetic sentences, not real patients): 109 emergency sentences, all 109 got `LEVEL: emergency` (answer check also fired on 106); 91 ordinary sentences, 0 got emergency (84 routine, 7 urgent), 0 answer-check alarms. Every reply carried a LEVEL line. Limits: single-sentence turns, no conversation history, sentences are partly the ones used to tune the phrase list, one run only (model answers vary), Telugu/Hindi sentences are my own drafts. Not clinician reviewed.
- Front-end audit and fixes (12 Dec 2026): measured in a browser pane at 320, 375 px and desktop. Fixed: every button, link and dropdown is now at least 44 x 44 px (the footer 112 link was 34 x 39; selects 35, chips and history 40); the Private beta badge is 12 px (was 10); the access-code box shows a keyboard focus ring; on phones 360 px wide or less the header wraps so the history button is no longer clipped (it overflowed by about 25 px at 320). `tests/test_touch_targets.py` guards these rules. Not done: web app manifest (PWA, a planned step), screen-reader test, real phone mic test, front-end automated tests beyond these style checks. Not committed.
- UI pass (12 Dec 2026): (1) the emergency card now has a 56 px, 20 px-text call button, sticks to the top of the answer area while scrolling, and the orb shrinks and the reply text gets smaller in emergency so the card is on the first screen; (2) the "Voice is unavailable" toast now sits at the top and is not shown at all over an emergency card (it used to cover the Type/Talk/Summary buttons and could cover the call button); (3) dark theme that follows the phone setting (deep teal-black ramp, same teal and red; text contrast 4.5:1 or better is checked by a test; theme-color meta for both). Checked in a browser pane at 320, 375 and 1024 px, light and dark, including the consent screen, emergency card, quick check and history drawer. Not done: the dock was left as it is (five controls, the Talk button already leads; judged a taste call, not a defect); no manual dark/light switch (follows the phone only); not tried on a real phone; screen-reader test still open. Not committed.
- Glass/depth touches (12 Dec 2026, owner asked for "advanced" button/glass effects only where they fit): a bright top-edge highlight on round controls, chips and selects (same as the glass cards), a convex gloss on the Talk button, and a soft teal ring on Talk while listening. Deliberately NOT added: extra blur layers, cinematic/animated backgrounds, parallax or particles (battery and low-end phones, and they would compete with the orb and the emergency card). A test caps backdrop blur at today's count. Reduced-motion is respected. Not committed.
- Real-key check and what-if fix (12 Dec 2026, [Measured], few cents): with the real Gemini/Sarvam keys on a throwaway copy, 2 typed answers (English, Telugu), a doctor search (Hyderabad, 9 results) and a speech round trip all worked (STT transcribed the TTS audio exactly). It exposed a false alarm: "Should I worry if I get trouble breathing with a cold?" showed the emergency card. Fix: a narrow what-if guard in `app/safety.py` (`_hypothetical`): "if / in case / suppose" before the phrase in the same clause and no present-tense word, never for self-harm, English only. Anything about now ("if my father is having chest pain right now", "trouble breathing now, what if...") still escalates. Safety report unchanged (95/95 caught, 0/99 false alarms); 14 new tests. Not clinician-reviewed. Still open: Telugu/Hindi what-if wording, STT of a spoken what-if was not measured. Not committed.
- Whole-system cross-check (12 Dec 2026, owner asked for tester / front end / back end / AI / security / CEO-CFO views): 416 tests pass, ruff clean, `node --check` ok. Secrets: no real key in tracked files or history (one dummy `AIza` in a test). No `innerHTML`/`eval` in the front end, no inline styles or handlers, CSP `default-src 'self'`, CSRF header + origin check, body-size and audio limits, docs and OpenAPI routes off. Offline fuzz of 34 hostile inputs (100k-char text, NULs, SQL/HTML text, NaN and out-of-range coordinates, bad languages, garbage audio, traversal paths, missing CSRF header): no 5xx; the only 503s are "voice not configured" on a keyless copy, by design. Fixed: reply text had no `lang` attribute, so a screen reader would read Telugu with an English voice; `swapText` now sets `te`/`hi`/`en` from the script (6 tests; checked in the browser). Found, not changed: (1) typed text past 2,000 characters is cut, including the emergency check (a worry only if someone types a very long message); (2) latitude/longitude are not range-checked (harmless, goes to the geocoder); (3) the mic is not stopped when the page goes to the background; (4) no CI, so tests only run on this Mac; (5) Gemini error text (300 chars) is logged and could carry request details; (6) `GEMINI_PAID_TIER`, backup key, grievance contact still unset (the app says so itself at start-up). Not committed.
- Fixes from the whole-system check (12 Dec 2026, owner: "fix all problems first"): (1) the emergency check now reads typed text up to 10,000 characters (about 50 ms worst case); the AI and the saved copy still keep the first 2,000 (a worry that an emergency after a very long message was cut off is closed); (2) latitude/longitude out of range or NaN: a turn drops them and still answers, the doctor and locate pages refuse them with 422; (3) the Gemini error text is no longer logged, only its type and HTTP status; (4) the microphone stops when the page goes to the background while listening; (5) `.github/workflows/tests.yml` runs ruff, `node --check` and pytest on every push and pull request from the pinned `requirements.lock`, with no secrets. 10 new tests in `tests/test_hardening.py` (426 total). Not yet verified: the background-stop on a real phone, and the first GitHub Actions run (it will show on the pull request after the next push). Still the owner's: paid Gemini key, backup key, grievance contact, doctor review. Not committed.
