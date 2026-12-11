# MediMitra Voice: beta readiness and streaming roadmap

Written 6 Dec 2026 against commit `f70244a`. Evidence and line numbers describe that commit.

**Progress, 6 Dec 2026** (branch `fix/emergency-path`, offline tests only):

| Item | State | Still open |
|---|---|---|
| T-1 | Done | none |
| E-1 | Code and draft phrase corpus done | **Not accepted:** clinician and native-speaker review; spoken phrases through real STT |
| E-2 | Done for typed turns and failed saves | Speech stays behind limits (E-3 shows buttons). A new chat still creates a session, with its own limit, before the first turn |
| E-3 | Done; checked by hand in one desktop browser | Real phones (T-4) and automated browser tests (T-3). Strip text is English only |
| E-4 | Done except pre-rendered audio | Clips need the paid TTS calls (D-6) and a listening check; until then voice is fetched after the card |
| E-5 | Done | A cached greeting was not added |
| E-6 | Done | Telugu and Hindi wording review |
| L-1 | Started | Each turn returns and logs stage times (numbers only). Not yet: browser-side times, a report over many turns, real-provider baseline (needs approved paid calls) |
| L-2 (part) | Done | One reused connection for Sarvam calls. Streaming is not started |
| All other items | Not started | |
Short version: [BETA_SUMMARY.md](BETA_SUMMARY.md).

## 0. How to read this

**Evidence labels**

| Label | Meaning |
|---|---|
| **[Run]** | Executed on 6 Dec 2026 on a copy of the code, with fake providers and synthetic text (Appendix A) |
| **[Code]** | Read in the code or project docs; not executed |
| **[Assumption]** | Not verified. Platform and vendor behaviour is in this group because no external service was contacted |
| **[Rec]** | A recommendation |

Within each item, "Evidence" carries these labels and "Change" is always a recommendation.

**Priority:** P0 blocks the beta. P1 should be done before the beta unless you waive it. P2 can be done during the beta.
P3 is after the beta.
**Severity:** Critical (could delay emergency help or break a privacy promise), High, Medium, Low.
**Complexity** (one developer, excluding waits for reviewers): S up to 1 day, M 2 to 4 days, L 1 to 2 weeks.

**Baseline [Run]:** 91 tests passed and `ruff check app tests` was clean. Not run: `pip-audit`, any live provider call,
any browser or real-device test, any load test.

## 1. Invariants every change must keep

1. The red-flag check runs on the person's words, before the model. A model outage never hides an emergency.
2. No emergency or helpline number is guessed. Unknown country means "call your local emergency number".
3. Audio is never written to disk. No transcripts, replies, codes, tokens, cookies or raw IPs in logs.
4. Anonymous HttpOnly cookie identity; the database holds only HMACs.
5. Conversations are kept until the person deletes them; a backup restore never brings a deleted one back.
6. Consent is required before speech or text is sent to an AI provider.
7. A language is offered only when tested end to end.
8. CSP, CSRF check, size limits, rate limits and per-owner access checks stay in force.

Invariants 5 and 6 have gaps today (P-3 and P-2).

## 2. Workstream E: emergency-path reliability

### 2.1 The flow today, spoken turn [Code]

| # | Step | Where | If it fails or is slow |
|---|---|---|---|
| 0 | First turn only: create session, **synthesise greeting audio** | `app.js:300-309`, `main.py:287-296` | Listening starts only after greeting TTS and playback |
| 1 | Browser waits for 1.1 s of silence, builds a WAV | `app.js:23`, `213-246` | Fixed delay; constant noise runs to the 30 s cap |
| 2 | `fetch /api/turn` | `app.js:268-278` | **No timeout.** Orb taps are ignored while "Thinking" (`app.js:413`) |
| 3 | Consent, rate limit, session ownership, 200-question cap, one-turn-per-browser, wait for 1 of 4 slots (20 s) | `main.py:137-148`, `347-360` | 403, 429, 404 or 503 **before the words are looked at** |
| 4 | Speech to text (Sarvam, 30 s timeout, no retry) | `main.py:383`, `voice.py:66-87` | Error toast. **No emergency detection** |
| 5 | Save the user's words to SQLite | `main.py:391` | A write failure stops the turn before the safety check |
| 6 | `check_patient_text` | `main.py:420`, `safety.py:106` | Misses: see E-1 |
| 7 | If flagged and location known: geocode and hospital search, **awaited** | `main.py:425-429` | Delays the whole reply (15 s per HTTP operation; fallbacks can chain several) |
| 8 | Text to speech, **awaited** | `main.py:449` | Delays the reply by up to 30 s per operation; failure returns text only |
| 9 | Browser shows the emergency card, then plays audio | `app.js:339-345` | Good: card is drawn before playback |

**Dependencies**

| Service | Needed to detect | Needed to show the card today | Should be needed |
|---|---|---|---|
| Network and our server | Yes | Yes | Yes, but the browser must show call buttons when it fails |
| Sarvam STT | Yes for speech, no for typing | Yes for speech | Same, with a safe failure message |
| Gemini | No for flagged phrases | No | No |
| Sarvam TTS | No | **Yes (the response waits)** | No |
| Location | No | No | No |
| Hospital search | No | **Yes when location is known** | No |

An urgent sentence the rules miss falls through to Gemini. The prompt tells the model to escalate (`agent.py:60-65`),
but then Gemini is a hard dependency, and its failure message carries no emergency number (`main.py:155-157`).

### 2.2 Items

#### E-1 Red-flag misses and wrong negation: P0, Critical, M plus review time
- **Evidence [Run]:** 13 of 17 present-emergency phrases did not flag. They were chosen to stress the rules, so this is
  not a miss *rate*. Causes: `"na"` is treated as a negation but means "my" in romanised Telugu (`safety.py:49`), so
  "na gunde noppi" (my heart pain) is suppressed; "no, I have chest pain" is suppressed by the 3-word window
  (`safety.py:102-103`); a curly apostrophe or hyphen defeats the match; words between ("सीने में बहुत दर्द") and
  common wordings ("my chest hurts") are absent.
- **Change:** normalise Unicode, apostrophes and hyphens; stop negation at punctuation; require negators to be adjacent;
  fix `"na"`; add patterns that allow filler words; build a labelled phrase corpus per language.
- **Files:** `app/safety.py`, `tests/test_safety.py`, new fixture file under `tests/`.
- **Needs:** a clinician to agree the must-catch list; native Telugu and Hindi speakers to review wording.
- **Risk:** more false alarms. **Mitigation:** negative corpus with an agreed ceiling; the rules already prefer escalation.
- **Accept:** every must-catch phrase flags; false alarms on the negative set are at or below the agreed ceiling;
  existing safety tests pass.
- **Verify:** parametrised offline tests; then spoken phrases through real STT (T-5), because STT spelling decides
  what the rules see [Assumption: output script and spelling in code-mix mode are untested].

#### E-2 Nothing may block the safety check: P0, Critical, M
- **Evidence [Run]:** with the rate limit used up, or the conversation cap reached, typed "chest pain" returned 429.
  **[Code]:** the 20 s slot wait and the database write also come first.
- **Change:** for typed text, check right after consent and ownership, and return the emergency reply without slots or
  caps. For speech, keep spend limits before STT, but make every 429 or 503 show the call buttons (E-3). Run the check
  before saving, and never let a failed save suppress the reply.
- **Files:** `app/main.py`, `tests/test_api.py`.
- **Risk:** the fast path could be abused. **Mitigation:** it calls no paid service (see E-4) and keeps a generous
  separate limit.
- **Accept:** flagged typed text returns the emergency reply with limits exhausted, all slots busy and the save failing.
- **Verify:** failure-injection tests for each gate; consent requirement unchanged.

#### E-3 Browser fail-safe: P0, Critical, M
- **Evidence [Code]:** no request timeout; no cancel while waiting; errors show a toast only (`app.js:347-351`). The
  footer call link stays on screen, but nothing draws attention to it.
- **Change:** on any failed or slow turn, show a call strip built from the region data already loaded. Proposed: show it
  at 12 s, abort at 60 s, and let a tap cancel.
- **Files:** `app/static/app.js`, `index.html`, `app.css`.
- **Risk:** an aborted request may still be saved server-side. **Mitigation:** the history view shows it; do not auto-resend.
- **Accept:** with the server stopped, offline mode, or a hung request, call buttons appear within the limit, with no
  guessed number for unknown countries.
- **Verify:** browser tests (T-3) and airplane-mode test on real phones (T-4).

#### E-4 Send the emergency card first: P0, High, M
- **Evidence [Run]:** with fake 2 s hospital search and 2 s TTS, the emergency turn took 4.0 s; both are awaited.
- **Change:** respond as soon as the rules flag. The browser then fetches hospitals through the existing `/api/doctors`.
  Play pre-rendered audio for the fixed messages (at most 4 regions x 3 languages x 2 message types = 24 clips),
  falling back to text.
- **Files:** `app/main.py`, `app/static/app.js`, new static audio files, `app/safety.py` (clip lookup).
- **Needs:** approval for the paid TTS calls that render the clips; native-speaker listening check.
- **Risk:** clips drift from message text or numbers. **Mitigation:** a test that stores a hash of each source message.
- **Accept:** the emergency response makes no external call after STT; hospital failure changes nothing on the card.
- **Verify:** the probe above as a test, asserting no provider is awaited.

#### E-5 Greeting audio delays the first turn: P1, High, S
- **Evidence [Run]:** session creation took 2.0 s with a fake 2 s TTS. **[Code]:** a typed first turn also creates a
  session and waits for greeting audio it never plays (`app.js:280-286`, `331`).
- **Change:** let the client ask for a session without audio when a turn is waiting; consider a cached greeting.
- **Files:** `app/main.py`, `app/static/app.js`.
- **Accept:** a typed first turn triggers no greeting TTS. **Verify:** API test counting TTS calls.

#### E-6 Provider failures must degrade safely: P1, High, S
- **Evidence [Run]:** a geocoder connection error inside the model's tool call returned HTTP 500
  (`main.py:403` is outside any `try`). A speech-to-text outage returned 502 with no safety guidance.
- **Change:** return a tool error to the model for geocode failures; add one short line "If this is urgent, call <region
  number>" to AI and voice failure responses; give STT a shorter timeout and one retry within a fixed budget.
- **Files:** `app/main.py`, `app/voice.py`, `app/config.py`, `app/regions/`.
- **Risk:** a retry doubles cost and wait. **Mitigation:** retry only connection errors, within the budget.
- **Accept:** each provider outage gives a readable message with guidance; no 500.
- **Verify:** one failure-injection test per provider and failure type.

### 2.3 Target fallback behaviour [Rec]

| Failure | Person sees | Person hears |
|---|---|---|
| Offline or server unreachable | Call strip, "Cannot connect" | Nothing |
| STT down or empty | Call strip, "I could not hear you; type instead" | Optional cached clip |
| Gemini down or slow | "Cannot answer now" plus urgent-call line | TTS of that line |
| TTS down | Full text and emergency card | Pre-rendered clip for emergencies |
| Hospital search down | Emergency card unchanged; map link | Unchanged |
| No location or unknown country | "Call your local emergency number" | Same |
| Rate limit or server busy | Reason plus call strip | Nothing |

## 3. Workstream L: latency instrumentation

The documented "6 to 10 s typical" (`ARCHITECTURE.md`) has no instrumentation behind it: no stage timing exists in
`app/` [Code].

### 3.1 Stages and timestamps [Rec]

| Metric | From and to | Where measured |
|---|---|---|
| `endpoint_ms` | last voiced frame to utterance finished (about 1100 ms by design) | browser |
| `encode_ms` | WAV build | browser |
| `session_ms` | session creation, first turn only | browser and server |
| `request_ms` | request sent to response parsed (includes upload and download) | browser |
| `queue_ms` | wait for a turn slot | server |
| `read_ms` | audio read and length check | server |
| `stt_ms` | Sarvam speech to text | server |
| `db_ms` | saves and history load | server |
| `safety_ms` | red-flag check | server |
| `llm_ms[]` | each Gemini attempt: model, outcome, duration | server |
| `geocode_ms`, `search_ms` | tool calls | server |
| `tts_ms` | Sarvam text to speech | server |
| `server_total_ms` | handler entry to response | server |
| `play_start_ms` | response received to audio `playing` event | browser |
| `rearm_ms` | playback end to microphone listening | browser |
| `barge_stop_ms` | interrupt tap to silence | browser |

**End-to-end latency** = last voiced frame to first audible answer. Also report **system latency** = end-to-end minus
`endpoint_ms`. Report p50, p95, max and sample size, split by path (chat, doctor search, emergency, notice, error),
input (speech or typed), language, model used and first versus later turn. Never average across paths.
Use monotonic clocks on each side and never subtract a server time from a browser time.

### 3.2 What must not be collected

No transcript, reply, audio, title, coordinates, place name, session id, cookie, device hash, IP, or red-flag reason.
Allowed: durations, language code, path, model name, status code, audio length and reply length in coarse buckets,
and a random per-turn id that is stored nowhere else. Round record times to the hour, so an "emergency" row cannot be
matched to a stored conversation.

#### L-1 Server stage timing: P1, High, M
- **Change:** a small timing recorder around each stage; one JSON line per turn in `data/metrics.jsonl`, mode 600,
  deleted after 30 days. No new dependency.
- **Files:** new `app/metrics.py`; `app/main.py`, `app/agent.py`, `app/admin.py` (prune), `docs/DATA_LIFECYCLE.md`.
- **Needs:** your approval of the field list and retention (decision D-8).
- **Risk:** content leaking into metrics. **Mitigation:** a fixed field allow-list and a test that sends marker text and
  location, then searches the file for them.
- **Accept:** every turn, including failed ones, has one record containing only allowed fields.
- **Verify:** that leak test, plus stage-sum versus total within a small tolerance.

#### L-2 Browser timing: P1, Medium, S
- **Change:** record the browser metrics in memory; show and copy them only under the existing `?debug=1`.
  Nothing is uploaded during the beta.
- **Files:** `app/static/app.js`.
- **Accept:** a tester can copy numbers for 20 turns. **Verify:** manual check on iPhone and Android.

#### L-3 Baseline run: P1, Medium, S
- **Change:** at least 30 turns per language and path with scripted synthetic questions; summarise with the
  `latency_report.py` script from the voice testing skill.
- **Needs:** L-1, L-2, the paid Gemini key (free-tier fallback would distort results), approval for provider cost.
- **Accept:** a dated table with sample sizes; budgets agreed from it. Starting proposal, not measured: non-tool speech
  turn p95 end-to-end at most 10 s; emergency card p95 at most 4 s after the person stops speaking.

#### L-4 Low-risk speed-ups: P2, Medium, S
- **Evidence [Code]:** a new HTTP client, and so a new TLS handshake, for every Sarvam call (`voice.py:75`) and map call
  (`doctors.py:148`).
- **Change:** one shared client per service, closed on shutdown. Re-measure before and after.
- **Accept:** measured improvement or the change is dropped.

## 4. Workstream H: hosting

### 4.1 Comparison

| Concern | Mac plus Cloudflare Tunnel | Vercel (`index.py`, `vercel.json`, Mumbai) |
|---|---|---|
| Persistent storage | Local disk [Code] | No durable local disk; code comments expect a per-instance `/tmp` database (`config.py:41-42`) |
| SQLite | Fits one process, WAL [Code] | Data differs per instance and is lost on recycle [Assumption] |
| Consent and history | Work | Consent is per database, so a new instance would answer 403 (`main.py:137-140`) [Code, inferred] |
| Identity secret | Kept in `data/.device_secret` | Regenerated per instance unless `DEVICE_SECRET` is set (`identity.py:24-33`) |
| Deletion ledger and backups | Work (not scheduled yet) | The ledger file and backup tooling have nowhere durable to live |
| Rate limits, slots, busy flag | Correct with one worker | Per instance, so limits and spend caps weaken |
| Background tasks | launchd | Would need an external store and scheduler [Assumption] |
| Uptime | One machine: power, network, sleep, updates | Platform managed [Assumption] |
| Deployments | Manual restart; short outage | Automated, with rollbacks [Assumption] |

The default database path `./data` (`config.py:17`) also has to be redirected on Vercel. Whether any Vercel deployment
is live today was **not checked**.

**[Rec] Keep Mac plus a named Cloudflare Tunnel for the closed beta** (matches decision 15) and treat the Vercel entry
point as unsupported. Trade-off: you accept one machine as a single point of failure in exchange for keeping every
privacy mechanism working unchanged. Next step after the beta, if uptime matters: one small server or container with a
persistent volume (a `Dockerfile` exists). Making Vercel work would mean a hosted database, a shared rate-limit store
and a reworked deletion and backup design.

#### H-1 One supported hosting path: P0, Critical, S
- **Change:** stable named tunnel per `OPERATIONS.md` section 2. Confirm no Vercel deployment is serving users, then
  remove or clearly disable `index.py` and `vercel.json`. Testers save recovery codes before the hostname changes.
- **Needs:** decisions D-1 and D-2; a domain.
- **Risk:** the hostname change disconnects browsers once. **Mitigation:** announce it.
- **Accept:** one public URL; `/api/me` reports `secure_cookie: true`; history survives a restart and reboot.

#### H-2 Run it as a service and watch it: P1, High, M
- **Evidence [Code]:** the launchd jobs are examples, not installed (`STATUS.md`); `/healthz` only returns "ok".
- **Change:** install the jobs; add an external uptime check; set provider budget alerts.
- **Risk [Assumption, check first]:** the project sits in `~/Downloads`, which macOS may protect from background jobs;
  a user-level LaunchAgent starts only after login.
- **Accept:** after an unplanned reboot the service returns without help, or the limitation is written down; an outage
  alerts you within 5 minutes.
- **Verify:** reboot test, kill-process test, tunnel-drop test.

#### H-3 Backups that can actually restore: P0, Critical, S
- **Evidence [Code]:** no live backup key and no schedule (`STATUS.md`). Backups contain the database only
  (`admin.py:70-88`), not `data/.device_secret` or `data/deletions.jsonl`. Losing the Mac would leave restored
  conversations unreachable and deletions unrecorded.
- **Change:** generate the key, schedule daily backups, keep an off-machine copy, and keep the secret and ledger
  somewhere durable and separate from the backup key.
- **Needs:** P-3 first for safe restores; decision D-7.
- **Accept:** restore on a second machine or clean folder recovers a test conversation and does not resurrect deletions.

## 5. Workstream P: privacy and security

Already in place [Code]: versioned consent, HMAC identity and recovery codes, owner checks on every conversation route,
CSRF and CSP, size limits, cascade delete with `secure_delete`, no access log under `run.sh`, `.env` gitignored, and
model output rendered with `textContent`. The model's only tool is a read-only search, so prompt injection has little
to act on.

### 5.1 Technical requirements

#### P-1 Coordinates are sent to Gemini and the notice does not say so: P0, Critical, S
- **Evidence [Run]:** latitude and longitude (3 decimals) appear in the model's context (`main.py:438-442`). The notice
  says location goes to the map service (`index.html:177`).
- **Change:** send only "location is known"; the doctor tool already uses the coordinates server-side. A typed town is
  also sent today: drop it too, or disclose it.
- **Files:** `app/main.py`, `tests/test_api.py`; possibly the notice and `NOTICE_VERSION`.
- **Risk:** answers lose local context. **Accept:** no coordinates in any model request; doctor search still works.

#### P-2 Summary works without current consent: P0, High, S
- **Evidence [Run]:** after a notice version change, `/api/turn` returned 403 but `/api/summary` returned 200 and called
  the model (`main.py:483-492` depends on `device`, not `consented`).
- **Change:** require `consented`. **Accept:** 403 without current consent; viewing and deleting still work.

#### P-3 A restore undoes withdrawal and recovery changes: P0, High, M
- **Evidence [Run]:** restoring an older backup after "delete everything" brought back the consent record, recovery code
  and consent events. Conversations correctly stayed deleted. **[Code, not run]:** restoring a backup taken before a
  recovery would also move history back to the old identity and revive the used code (`admin.py:104-137`).
- **Change:** also ledger withdrawn identities, consumed codes and identity moves (hashes only), and re-apply them.
- **Files:** `app/ledger.py`, `app/store.py`, `app/admin.py`, `tests/test_api.py`, `docs/DATA_LIFECYCLE.md`.
- **Risk:** ledger format change. **Mitigation:** old lines stay valid.
- **Accept:** after restore, withdrawn identities have no rows and used codes stay dead.

#### P-4 Limit who can reach the beta: P1, High, S
- **Evidence [Code]:** anyone with the URL can consent and spend provider credit; limits are per IP and in memory.
- **Change:** invite gate (Cloudflare Access, or a shared invite code) plus provider quota caps.
- **Needs:** decision D-4. Cloudflare Access collects tester email addresses, so the notice would need updating.
- **Accept:** an uninvited browser cannot reach paid endpoints.

#### P-5 Log retention and access logs: P1, Medium, S
- **Evidence [Code]:** the 90-day proposal is not enforced (`OPERATIONS.md` section 4). The Docker command does not
  disable access logs, unlike `deploy/run.sh`.
- **Change:** rotation with deletion; add `--no-access-log` to the Dockerfile.
- **Accept:** logs older than the agreed period are gone; no raw IP in any log.

#### P-6 Smaller gaps: P2, Low, S each
- Google Fonts loads from Google on every visit and is not listed as a processor (`index.html:8-9`). Self-host or disclose.
- Saved town and country stay in the browser after "delete everything" or "disconnect" (`app.js:704-707`).
- `data/smoke.db` and the 14 orphaned conversations await your decision (`OPERATIONS.md` section 7).
- Re-run `pip-audit` and a secret scan before the beta (`STATUS.md` reports clean on 29 Nov; not re-run).

### 5.2 Operational requirements (owner)

| Requirement | Priority | State |
|---|---|---|
| Paid Gemini project, then `GEMINI_PAID_TIER=true`, budget and quota caps | P0 | Not done [Code] |
| `GRIEVANCE_CONTACT` filled with a consenting contact | P0 | Not done [Code] |
| Written breach-response procedure | P0 | None [Code] |
| Data-processing terms: Google, Sarvam, Cloudflare | P0 for real health data | None in place [Code] |
| Telugu and Hindi privacy notice | P1 | Not done [Code] |
| FileVault on; `data/` excluded from Time Machine | P1 | Not checked |

### 5.3 Matters for professional review (not engineering decisions)

**Legal** (detail in `PRIVACY_READINESS.md` section 8): lawful basis and adequacy of the consent checkbox for health text;
indefinite user-controlled retention and its fit with DPDP Rules 6(1)(e) and 8(3); proof of consent after withdrawal;
log retention period; age assurance; grievance officer and representatives; processor agreements and transfers; breach
notification duties; whether symptom guidance makes this a medical device; cookie rules outside India.

**Clinical:** the red-flag list and emergency wording (E-1, E-4); the prompt's medicine rules.

## 6. Workstream T: testing and beta validation

"Today" says whether an automated test exists. "Yes" means it was among the 91 that passed.

| ID | Scenario | Method | Today |
|---|---|---|---|
| N1 | Health question in Telugu, Hindi, Tenglish, English | Real providers and native speaker | Telugu clip checked manually (`STATUS.md`); not re-run |
| N2 | Doctor search by speech, with and without location | Mocked API, then real | Partial |
| N3 | Multi-turn follow-up and medicine teach-back | Human review | No |
| N4 | History, rename, continue, summary | API automated, browser manual | API yes |
| W1 | Offline before sending; drop during upload and during response | Browser automated and real phone | No |
| W2 | Slow 3G or weak signal, long utterance | Real phone | No |
| W3 | Wi-Fi to mobile switch mid-turn | Real phone | No |
| S1 | STT timeout, 429, 5xx, empty transcript | API automated | No |
| S2 | Noise, silence, two speakers, far microphone | Real phone | No |
| S3 | Accuracy per language on a labelled set | Consented or synthetic audio, real STT | No |
| O1 | Gemini timeout, quota, both models down | Automated | Yes (agent level) |
| O2 | TTS failure | API automated | Yes |
| O3 | Maps and geocoder failure, including inside the tool call | API automated | Search yes; tool geocode **fails** [Run] |
| O4 | Database locked or disk full | API automated | No |
| M1 | Must-catch and must-not-catch phrase corpus | Automated | Small set; gaps [Run] |
| M2 | Emergency with each gate and provider failing | API automated | Only "no AI key" |
| M3 | Crisis phrases and lines per country and language | Automated plus reviewer | Yes (partial) |
| M4 | Spoken emergency on real phones, noisy room | Real phone | No |
| M5 | Model handling of urgent phrases the rules miss; no dose advice | Real model, human graded | No |
| D1 | Delete one, delete all, bytes gone from DB and WAL | Automated | Yes |
| D2 | Restore does not resurrect conversations | Automated | Yes |
| D3 | Restore keeps withdrawals and used codes | Automated | **Fails** [Run] |
| D4 | No content or location in logs or metrics | Automated | No |
| D5 | Other browser cannot read or delete | Automated | Yes |
| D6 | Consent required on every AI route | Automated | **Fails** for summary [Run] |
| X1 | CSRF, size limits, rate limits, cookie flags | Automated | Yes |
| H1 | Reboot, process kill, tunnel drop, restore drill | Manual on the host | Restore drill 29 Nov (`OPERATIONS.md`); others no |
| R1 | iPhone Safari and Android Chrome: mic, speaker route, silent switch, interruption by a call | Real phone | No |

#### T-1 Tests must not touch the live database: P1, Medium, S
- **Evidence [Code]:** `tests/conftest.py` imports `app.main`, which runs `create_app()` at import (`main.py:515`) using
  the real `.env` and `./data`. Running the suite in the project folder opens the live database.
- **Change:** build the module-level app lazily, or point tests at a temporary path before import.
- **Accept:** the suite runs with `data/` absent and leaves it absent.

#### T-2 Failure-injection and emergency tests: P0, High, M
Covers S1, O3, O4, M1, M2, D3, D4, D6. Written alongside each fix, failing first.

#### T-3 Browser end-to-end tests: P1, Medium, M
Uses the existing fake-microphone hook (`app.js:167`). Needs approval to add Playwright. Covers N4, W1, and E-3.

#### T-4 Real-device pass: P0, High, M
R1, W1 to W3, S2, M4 on at least one iPhone and one Android phone, recorded with date, device, OS and result.

#### T-5 Speech and answer quality: P1, High, M
S3, N1, M5, with at least 50 utterances per offered language. Costs provider credit; needs approval and native speakers.
Never use real users' recordings.

Also add continuous integration (lint, tests, audit) once a remote exists: P2, S. No workflow folder exists today [Code].

## 7. Phase 2: streaming (after Phase 1 is accepted)

Vendor streaming support (Sarvam STT and TTS, Gemini streaming with tool calls), prices and data terms were **not
verified**. S2-0 comes first and can change the plan. Keep: orb UI, microphone worklet, `safety.py`, `agent.py` prompt
and tool, `store.py`, identity, regions, doctor finder, and `/api/turn` as the fallback path.

**Target [Rec, to be re-set from L-3]:** first audible answer at most 2.5 s p95 after end of speech is detected, for
turns without a doctor search.

| ID | Work | Reuses | Files | Priority, size |
|---|---|---|---|---|
| S2-0 | Verify vendor capabilities; one-page design; spike on synthetic audio | Existing keys | none (throwaway) | P3, S |
| S2-1 | Streamed response over HTTP: text first, then sentence-by-sentence TTS from a streamed Gemini reply | STT, safety, upload unchanged | `main.py`, `agent.py`, `voice.py`, `app.js` | P3, L |
| S2-2 | Playback queue: ordered chunks, no gaps, orb follows audio, iPhone speaker route | Audio element path | `app.js` | P3, M |
| S2-3 | Interruption: tap first, cancel Gemini and TTS server-side; then voice barge-in with echo cancellation | Existing tap | `app.js`, `main.py` | P3, M |
| S2-4 | Turn management: turn ids, one explicit state machine, discard late chunks, adaptive end-of-speech | Existing VAD | `app.js`, `main.py`, `store.py` | P3, M |
| S2-5 | Streaming speech recognition over WebSocket, **only if** L-3 and S2-1 results show STT or upload is still a large share | Worklet | new route, `voice.py`, `app.js` | P3, L |
| S2-6 | Network resilience: fall back to `/api/turn`, no duplicate saves, reconnect limits | Existing route | `app.js`, `main.py` | P3, M |

| ID | Dependencies | Main risk and mitigation | Accept when | Verify by |
|---|---|---|---|---|
| S2-0 | Phase 1 baseline; approval for spike cost | Vendor lacks a feature: keep the batch component | Each capability marked confirmed or not, with source | Spike measurements |
| S2-1 | S2-0 | Tool calls mid-stream: speak only after the tool round | First-audio target met; emergencies never reach the model | Before and after L-1 metrics; safety-before-model test |
| S2-2 | S2-1 | iOS autoplay and routing: keep single-clip fallback | No audible gap or overlap on both phones | Real-device listening |
| S2-3 | S2-1, S2-2 | Speaker echo triggers barge-in; iPhone releases the mic during playback (`app.js:373-374`), so tap may remain the only option there | Audio stops within 300 ms; provider work is cancelled | Timed device test; cancellation test |
| S2-4 | S2-1 | Interrupted turns saved wrongly: store what was actually delivered | No stale audio or duplicate turns | State-transition tests |
| S2-5 | S2-0, S2-4 | WebSocket bypasses the HTTP guard middleware (`main.py:82`), so origin, consent, size and rate checks must be rebuilt | Same security tests pass on the socket | X1 and D6 repeated for the socket |
| S2-6 | S2-1 | Retries double cost: bounded retry | Drop mid-answer leaves text and call buttons visible | W1 to W3 repeated |

**Safety in streaming:** the check still runs on the final transcript before any model token. A partial-transcript match
may only *add* call buttons early; it never decides that something is not an emergency, because a negation can arrive
later. Audio stays in memory.

## 8. Critical blockers for a safe beta

1. E-1 emergency phrases missed, including a romanised Telugu negation bug.
2. E-2 limits and saves can stop the safety check.
3. E-3 the browser can wait forever with no emergency prompt.
4. E-4 the emergency card waits for hospital search and TTS.
5. P-1 coordinates sent to Gemini without disclosure.
6. P-2 summary bypasses current consent.
7. P-3 and H-3 backups: restore undoes withdrawals, and no working backup exists.
8. H-1 no single stable, supported hosting path.
9. Owner items: paid Gemini, privacy contact, breach procedure, processor terms, legal view on consent.
10. T-2 and T-4 the fixes tested, and a real-phone pass.

## 9. Can wait until after the beta

All of Phase 2; L-4; P-6; continuous integration; second STT or TTS vendor; non-Indian English voice; more languages and
countries; EEA, UK and US launch work (if D-3 limits the beta to India); shared rate-limit store and NAT fairness;
moving off the Mac; moving blocking SQLite calls off the event loop; translating emergency "reason" labels.

## 10. Recommended order

| Step | Items | Why here |
|---|---|---|
| 0 | Decisions D-1 to D-10; start clinician, legal and native-speaker reviews | Longest waits |
| 1 | T-1 | Safe test runs before changing code |
| 2 | E-1, E-2, E-6, with T-2 | Highest harm, server only |
| 3 | E-4, E-3, E-5 | Emergency delivery to the screen |
| 4 | P-1, P-2, P-3 | Privacy promises |
| 5 | L-1, L-2 | Measure the fixed system |
| 6 | H-1, H-3, H-2, P-4, P-5, owner items | Stable, guarded, recoverable service |
| 7 | T-3, T-4, T-5, L-3 | Validate and baseline |
| 8 | Go or no-go against section 11 | |
| 9 | S2-0 onward | Streaming, guided by the baseline |

Rough engineering effort for steps 1 to 7: 3 to 5 weeks for one developer [Assumption], excluding review waits.

## 11. Definition of "Beta Ready"

A **closed, invite-only beta for adults**, of a size and country you set (proposal: up to 20 testers, India), where all
of these hold with recorded evidence:

- [ ] Every P0 item meets its acceptance criteria; each P1 is done or waived by you in writing.
- [ ] The agreed must-catch corpus passes 100 percent, and a clinician has reviewed the list and wording.
- [ ] A flagged emergency shows call buttons with TTS, Gemini and maps all down.
- [ ] Any failed or hung request shows call buttons.
- [ ] Full automated suite and lint pass on the release commit; dependency audit and secret scan re-run.
- [ ] Real iPhone and Android pass recorded.
- [ ] Each offered language tested end to end with a native speaker.
- [ ] Latency baseline published with sample sizes, and budgets agreed.
- [ ] `python -m app.admin readiness` reports no configuration blockers.
- [ ] Backup and restore drill passed on the release version.
- [ ] Stable URL, service restarts by itself, uptime alert and budget alerts active.
- [ ] Legal view obtained on consent and notice; notice matches actual data flows.
- [ ] Testers told: not a doctor, not an emergency service, single server, how to report a problem.
- [ ] A stop rule: who can take the service down, and for what (for example any missed emergency).

Beta Ready does **not** mean production-ready, clinically validated or legally compliant.

## 12. Decisions needing your approval

| ID | Decision | Recommendation |
|---|---|---|
| D-1 | Hosting for the beta | Mac plus named tunnel; retire the Vercel entry point |
| D-2 | Domain and Cloudflare account for the named tunnel (possible cost) | Approve |
| D-3 | Beta countries and size | India, up to 20 invited adults |
| D-4 | Invite gate | Cloudflare Access, with a notice update |
| D-5 | Paid Gemini project and monthly spend cap | Approve, with alerts |
| D-6 | Paid calls for emergency clips, baseline and speech tests | Approve with a fixed cap |
| D-7 | Where the backup key, device secret and off-machine backups live | Password manager plus separate encrypted storage |
| D-8 | Metrics fields and 30-day retention; log retention period | As in 3.2; 90 days for logs pending legal view |
| D-9 | Clinician, legal and native-speaker reviewers | Name them early |
| D-10 | Adding test-only dependencies (Playwright) | Approve |

Also needed before step 6: privacy contact, and what to do with `data/smoke.db` and the orphaned conversations.

## Appendix A: probe results, 6 Dec 2026

Run on a copy of `app/` and `tests/` at `f70244a`, without `.env` or `data/`, with fake keys and providers. The probe
script was temporary and is not part of the project; T-2 turns these into permanent tests.

**Red-flag phrases (all meant as a present emergency)**

| Flagged | Missed |
|---|---|
| I have chest pain | no, I have chest pain |
| I do not know why but chest pain | it is not stopping, heavy bleeding |
| he is not waking up | na gunde noppi |
| नहीं पता क्यों सीने में दर्द | na chati noppi ga undi |
| | I can’t breathe (curly apostrophe) |
| | my chest hurts badly |
| | pain in the chest |
| | सीने में बहुत दर्द हो रहा है |
| | నాకు ఛాతీలో నొప్పి |
| | ఊపిరి తీసుకోలేకపోతున్నాను |
| | I am having a heart-attack |
| | she took all the sleeping pills |
| | I want to end it all |

**API behaviour**

| Probe | Result |
|---|---|
| Rate limit used up, typed "chest pain" | 429 |
| Conversation cap reached, "chest pain" | 429 |
| New session with 2 s fake TTS | 2.0 s |
| Emergency turn with 2 s fake search and 2 s fake TTS | 200 with card after 4.0 s |
| Speech turn with STT unreachable | 502, no safety guidance |
| Geocoder error inside the model's tool call | 500 |
| Coordinates present in model context | Yes |
| Notice version changed: turn, then summary | 403, then 200 with model called |
| Restore after withdrawal (sessions, consents, recovery codes, consent events) | 0, 1, 1, 2 (before restore: 0, 0, 0, 1) |

## Appendix B: skills used

`medimitra-architecture-review`, `voice-pipeline-architecture`, `voice-latency-quality-testing`, `voice-privacy-consent`,
`ai-llm-agents` (loaded earlier), plus `devops-deploy`, `security-performance` and `test-master` for this plan.

## Appendix C: remaining fields for the shorter items

Completes files, dependencies, risks and verification where an item above does not state them.

| Item | Files | Depends on | Risk and mitigation | Verify by |
|---|---|---|---|---|
| E-5 | as listed | none | Greeting lost when it is wanted: keep it for orb-started chats | API test |
| L-2 | `app.js` | none | Timing code disturbs audio: marks only, no extra processing | Compare turns with and without `?debug=1` |
| L-3 | new results note in `docs/` | L-1, L-2, D-5, D-6 | Unrepresentative network: record device and connection | Report script output and raw numbers |
| L-4 | `voice.py`, `doctors.py`, `main.py` | L-3 | Stale pooled connections: timeouts and one reconnect | Existing tests, before and after timing |
| H-1 | `index.py`, `vercel.json`, `deploy/`, `HOSTING.md` | D-1, D-2 | as listed | `/api/me` check, restart and reboot |
| H-2 | `deploy/`, `HOSTING.md` | H-1 | as listed | as listed |
| H-3 | `app/admin.py`, `deploy/`, `OPERATIONS.md` | P-3, D-7 | Key and backups lost together: store apart | Restore drill |
| P-1 | as listed | D-8 not required; notice wording if town kept | as listed | Test capturing the model request |
| P-2 | `app/main.py`, `tests/test_api.py` | none | Returning users must re-accept first: the UI already shows the notice on 403 | API test after version change |
| P-3 | as listed | none | as listed | Restore tests for withdrawal and recovery |
| P-4 | Cloudflare settings or `main.py`, notice | H-1, D-4 | Testers locked out: document a support route | Request from an uninvited browser |
| P-5 | `Dockerfile`, host log rotation, `OPERATIONS.md` | D-8 | Evidence deleted too early: legal view on period | Inspect logs after rotation |
| P-6 | `index.html`, `app.css`, `app.js`, CSP in `main.py` | approval to add font files | Layout shift: visual check | Browser network panel and storage |
| T-1 | `app/main.py`, `tests/conftest.py`, `index.py`, `deploy/run.sh` | none | Start command breaks: keep `app.main:app` working | Suite with `data/` absent; server start |
| T-2 | `tests/` | fixes in E and P | Tests that mock away the fault: fail first | Suite output |
| T-3 | new `tests/e2e/`, `requirements` | D-10, E-3 | Flaky audio timing: assert on states, not durations | Repeated runs |
| T-4 | new results note in `docs/` | E and P fixes, H-1 | Too few devices: name the testers' phone types first | Signed-off checklist |
| T-5 | new fixtures and results note | D-6, D-9, D-5 | Synthetic audio flatters accuracy: include consented noisy recordings | Word error rate per language with sample size |

**Phase 2 severity and evidence:** all S2 items are severity Low (speed and comfort, not a defect) and priority after
beta. The evidence is the one-request turn: the browser sends a whole WAV and receives the whole answer and MP3 at once
(`main.py:332-452`, `app.js:327-352`; decision 6 in `DECISIONS.md`).
