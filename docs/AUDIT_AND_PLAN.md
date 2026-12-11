# MediMitra audit, engineering brief and step plan (11 Dec 2026)

Status: steps 1 and 2 done, and parts of step 4 (11 Dec 2026, nothing committed since `11d7c66`); the rest waits for the owner's go-ahead one at a time.
Labels: **[Measured]** = run in this audit, **[Docs]** = taken from the project's own docs and not re-checked here,
**[Not audited]** = not looked at yet, **[Rec]** = recommendation.

## 1. Engineering brief (the standing instructions for every step)

**Product.** A voice health companion for people who speak Telugu, Hindi, English or a mix, on a phone. A person
speaks; a short spoken answer comes back quickly, safely and privately.

**Roles to hold at once.** Full-stack engineer (FastAPI, SQLite, vanilla JS), voice/AI engineer (Sarvam STT/TTS,
Gemini with a tool), front-end engineer (mobile first, accessible), QA (tests first), security and privacy reviewer,
and the person's own point of view: a worried relative at night on a mid-range phone with a weak connection.

**Rules that never bend** (from `docs/BETA_ROADMAP.md` section 1 and the owner's instructions)
1. Emergency detection is deterministic, runs before the model, and a provider outage never hides it.
2. Privacy safeguards stay: anonymous cookie identity, consent versioning, no audio kept, deletion ledger, encrypted backups.
3. Evidence before claims: a step is done only when a test or a measurement shows it.
4. Tests first, watched failing, then the smallest change. Surgical diffs; no unrelated clean-ups.
5. Ask before: paid calls (state the cost first), downloads, new vendors, hosting changes, deploys, data deletion.
6. Never read or print secrets; `.env` stays out of git; the live `data/` folder is never touched by tests.
7. One commit per step, only when the owner says so; nothing is pushed without being asked.

**Definition of done for a step.** Tests green (`pytest`, `ruff`, `node --check`), the behaviour seen working
(browser pane or a measured run), docs (`STATUS`, `DECISIONS`) updated, known limits written down.

## 2. Audit findings

### 2.1 Safety: the red-flag detector [Measured]
Probe of `app/safety.py` with 23 plausible spoken sentences (18 emergencies, 5 ordinary):

| Result | Count | Detail |
|---|---|---|
| Emergencies caught | 9 of 18 | chest pain, breathing, fits, bleeding in several wordings |
| Emergencies missed | 9 of 18 | stroke described in plain words ("mouth is crooked"), thunderclap headache, sick baby not feeding, choking, drowning, severe burns, low-sugar confusion, tablet overdose by count, "ending everything", Telugu "పాము కరిచింది" and "స్పృహ కోల్పోయింది", Hindi "bachche ko tez bukhar aur jhatke" |
| Ordinary questions wrongly escalated | 2 of 5 | "poison ivy rash question", "what is a seizure" |

Why it matters: the model prompt also lists danger signs, so some misses may still be caught downstream, but the
rule is that the safety net does not depend on the model. All 14 cases are fixed and now pass as normal tests in
`tests/test_safety_coverage.py` (step 1). The probe is a small sample, not a clinical validation. [Rec] have a clinician review
the final phrase list before real users.

### 2.2 Carried from the project's own docs [Docs]
- Spoken emergencies wait for speech-to-text to finish before the check runs.
- Location coordinates are sent to Gemini and the privacy notice does not say so (roadmap P-1).
- Gemini free-tier key hit its quota; answers come from the slower backup model; a paid key is needed before real users.
- `/api/doctors` returns HTTP 500 on an unexpected search error.
- A cancelled or timed-out question is still finished by the server (wasted paid calls).
- Rate limits are per IP and in memory (carrier NAT shares one budget; a restart resets them).
- Backup key not generated, backups not scheduled, permanent hosting not chosen, grievance contact empty,
  Telugu/Hindi privacy notice missing.
- No front-end automated tests; no real iPhone/Android test; no real-provider latency numbers.
- Hindi relies on a device font; no installable app (PWA).

### 2.3 Reviewed after the first draft (11 Dec 2026)
- **Server error paths [Measured: code read + failing tests first]:** three real defects, all fixed (step 4, part): (a) a failing
  hospital search inside a turn crashed the whole turn with HTTP 500 and the answer was lost; (b) the same on `/api/doctors`;
  (c) any unexpected error returned a bare "Internal Server Error" with no emergency number. Tests: `tests/test_search_failures.py`.
- **Coordinates to Gemini (roadmap P-1) [Measured]:** the prompt carried the person's coordinates to about 110 m. They were not
  needed (the search reads them from the request). Removed from the prompt. The privacy notice wording is still pending (step 5).
- **Secrets scan [Measured]:** no key-like strings in tracked files or git history (one 4-character `AIza` prefix in a test).
  `.env`, `data/`, `*.db`, backup keys are git-ignored.
- **Audio capture code [Read only, no defect found]:** microphone watchdog, pause on silence, resume of suspended audio, and
  energy-based voice detection are present. Energy detection may keep listening in a noisy room until the 30 s limit; only a
  real-device test (step 7) can show this.

### 2.4 Still not audited [Not audited]
- Agent answer quality with real Gemini across languages (medicine and dose rules, tool use): needs paid calls and a working key.
- Dependency vulnerability scan: needs `pip-audit` (an install and network) with the owner's approval. Pins are in `requirements.txt`.
- Screen-reader and keyboard accessibility test.

## 3. Step plan (one at a time, each needs the owner's go-ahead)

| # | Step | Proof it worked | Cost / approval |
|---|---|---|---|
| 1 | **DONE** Close the detector gaps: tests exist; add phrase rules and patterns for the 14 cases, fix the two false alarms, keep every existing test green; add negation and "what is" question guards | the 14 xfails turn into passes (markers removed) and the existing 190+ tests stay green | free, offline |
| 2 | **DONE** Detector corpus: 95 emergency + 99 ordinary + 6 tricky labelled sentences in 5 groups (not 100+ per language; see section 6), a report and a regression floor | `python -m tests.safety_report`; `tests/test_safety_measure.py` | free; clinician review is the owner's |
| 3 | **Spoken emergency without waiting for speech-to-text**: decide the safe design first (discussion), then build | measured time to the emergency card for a spoken turn | design talk first; paid calls only after cost is stated |
| 4 | **Server robustness**: search outages and unexpected errors fixed (done); still open: abandoned turns keep working, per-device rate limits | tests with failing providers | free, offline |
| 5 | **Privacy notice fixes**: disclose coordinates to Gemini (P-1), Telugu/Hindi notice, grievance contact | notice text reviewed by the owner | owner text; legal review item |
| 6 | **Measure real latency and cost** with a small scripted run | p50/p95 per stage in `docs/` | paid calls: estimate shown first |
| 7 | **Phone and install experience**: real-device test, PWA manifest and icons, audio route checks | checklist run on iPhone and Android | the owner's phones |
| 8 | **Streaming** (roadmap Phase 2): first audio sooner | measured first-audio time | design discussion first |
| 9 | **Hosting, backups, monitoring**: generate the backup key, schedule backups, choose a host | restore test passes | approvals: Mac setup, hosting account, paid key |

Order follows the owner's earlier decision: beta readiness before streaming. Steps 1 to 5 are offline and free.

## 4. What the owner decides next
Go-ahead for step 1 (offline, free). After that, one step at a time.

## 5. Step 1 result (11 Dec 2026) [Measured]
- The 14 gaps pass: 12 missed emergencies caught, 2 false alarms removed (`poison ivy/oak/sumac`; short definition questions such as "what is a seizure" with no person in them).
- Guards: a definition question never hides self-harm wording; "what is happening, he has a seizure" still escalates.
- Suite: 229 passed (was 199 + 14 expected failures); ruff clean. Existing safety and corpus tests unchanged and green.
- Limits: still phrase-based, so unlisted wordings are missed; Telugu and Hindi coverage for the new groups is thin (snake bite, fainting, convulsions only). Step 2 builds the labelled corpus to measure that. A clinician should review the phrase list.

## 6. Step 2 result (11 Dec 2026) [Measured]
Report: `.venv/bin/python -m tests.safety_report`. Sentences are synthetic engineering drafts in `tests/safety_labelled.py`.

| Measurement | Result |
|---|---|
| First run on 95 emergency sentences, before rules were added for them | 27 caught (28%); 0 false alarms on 99 ordinary sentences |
| After adding wordings for the misses | 95 of 95, but this is the set the rules were written for |
| **Round-1 holdout**: 39 new emergencies and 30 ordinary, written after tuning, run once untouched | **9 of 39 caught (23%)**, 0 of 30 false alarms |
| Holdout after its misses were fixed (now development data) | 39 of 39, 0 false alarms |

Meaning: a hand-written phrase list does not generalise. It catches the wordings someone thought of and misses new ones
(for example "he was bitten by a cobra", "my mother is not responding to my voice"). The 95/95 figures are a regression floor, not
real-world recall. Not covered: dialects, speech-to-text errors, words mixed across languages, and sentences without a keyword.
The corpus is smaller than this plan first promised (100+ per language); Telugu has 25 + 12 romanised, Hindi 20 + 8 romanised.

[Rec] **New step 2b, design discussion first:** add a second, independent layer so safety does not rest on phrases alone, for
example a short model-based triage flag on every turn that can raise the same emergency card (it may only add alarms, never remove
one), and keep the phrase list as the guaranteed floor that works with no provider. Questions to settle: which model and its
latency and cost, what text may leave the phone, how false alarms are handled, and how a clinician reviews both layers.

## 7. Step 2b result (11 Dec 2026, built after the owner's go-ahead) [Measured offline only]
Built the add-only second layer (decision 33): the model's urgency line, a check of the answer, and a card that stays for about
three exchanges. Tests: `tests/test_second_layer.py` (22 cases, fake model); suite 260 passed.
- **Not measured:** whether the real Gemini follows the `LEVEL:` instruction every time, and how often it raises false alarms.
  If it omits the line the layer simply does nothing (the floor is unchanged). Measuring needs paid calls: owner's approval, cost first.
- **Known limits:** the answer check reads English, Telugu and Hindi phrases only; romanised Telugu is not read there (the model is
  told to answer in Telugu script). A reminder card makes the page stop listening each time (the person taps to continue).
- **Still open:** government-sourced rules (needs downloads, approval), the four-question emergency mode, clinician review.

## 8. Step 2c result: rules from government danger signs (11 Dec 2026) [Measured]
Sources (public PDFs, downloaded after the owner's approval, kept outside the repo; only the sign lists are reused here):
NHSRC "Operational Guidelines for Management of Common Emergencies, Burns and Trauma at Primary Care Level", Annexure 4 triage
form RED list (printed p.51) and GREEN list (p.53); MoHFW/NHM "F-IMNCI Chart Booklet 2023", Chart 2.1 emergency and priority
signs (p.9). Not downloaded: ASHA and CHO modules and the ICMR newborn triage (servers did not answer a header request).
- I turned each listed sign into everyday sentences (`tests/safety_gov.py`: 46 English, 8 Telugu, 7 Hindi) before changing any rule.
- **First untouched run: 26 of 61 caught (43%)**, 0 false alarms on 14 ordinary sentences. Misses were whole groups: confusion,
  hanging, drowning, heat stroke, scorpion, nose bleeding, burns of the face, stab wounds, exposed bone, neck injury, sexual
  assault, stridor, unresponsive, shock, child dehydration, "will not wake up", "cannot feed".
- After adding wordings (`GOV_PATTERNS` in `app/safety.py`, three new reasons): 61 of 61, now development data. 21 look-alike
  ordinary sentences are held unalarmed (`tests/test_safety_gov.py`, suite 356 passed).
- **Known false alarms left:** "I saw a road accident and he is injured" style mentions of injury; "no pulse oximeter at home"
  and a "what is snake bite first aid" question already alarmed before this step (not changed).
- **Not covered:** the documents' vital-sign thresholds (pulse, BP, SpO2) are not in speech; maternal and newborn lists (ICMR) not
  read; Telugu and Hindi are 8 and 7 sentences only. A clinician must review every wording before it is called safe.

## 9. Step 2d result: quick emergency check (11 Dec 2026) [Measured in a browser pane and by tests]
Built as decision 34. `tests/test_quickcheck.py` (6 tests: four questions in order, three languages each, no literal phone number,
no medicine or dose wording, file and dialog served). Browser pane: opened on desktop and at 375 px width; all-"no" path, "yes"
path, focus on the call button, focus returns to the opening button on close; the call button is 299 x 56 px on a phone.
- **Not done:** a test on a real phone with a real call; a screen-reader test; native-speaker and doctor review of the lines.
- **Open question for the owner:** whether a "yes" should also send the person's location to the hospital search (it does not now,
  to keep the check free of any request).
