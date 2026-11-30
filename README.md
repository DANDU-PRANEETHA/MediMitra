# MediMitra Voice

A multilingual, voice-first AI healthcare companion for **Telugu (`తెలుగు`)**, **Tenglish**, **Hindi (`हिन्दी`)**, and **English** speakers. Tap the orb, ask any health question out loud (or by typing), hear spoken guidance in your language, discover nearby doctors, and receive immediate deterministic emergency escalation before the AI is even called.

> **Disclaimer:** **MediMitra is not a doctor.** It provides general health information, guides patients to appropriate specialists, and surfaces emergency contacts. It never diagnoses conditions, prescribes medications, or changes dosages.

**Status:** Controlled private beta (`v1.1.0`). Run `python -m app.admin readiness` to inspect production blockers (see [docs/STATUS.md](docs/STATUS.md) and [docs/OPERATIONS.md](docs/OPERATIONS.md)).

![MediMitra Voice UI](docs/medimitra-ui.png)

---

## 1. Problem Statement & Solution

### The Problem
- **Language & Script Barriers:** Hundreds of millions of Telugu and Hindi speakers communicate naturally in regional languages or code-mixed speech (such as Tenglish), yet most digital health portals assume fluent English typing.
- **Safety Risks in Generic Chatbots:** Standard LLM chatbots can fail to escalate life-threatening symptoms during API outages, guess wrong regional emergency numbers, or generate unsafe medical/dosage claims.
- **Care Navigation & Prep Friction:** Patients struggle to summarize multi-day symptoms clearly for a clinic visit or locate nearby specialists without heavy account sign-ups.

### MediMitra's Solution & Target Users
MediMitra Voice provides a calm, zero-account, voice-first web interface powered by speech-to-text, safety-gated reasoning, and text-to-speech:
- **Primary Target Users:**
  - Telugu, Tenglish, Hindi, and Indian-English speakers seeking accessible, spoken health guidance.
  - Caregivers, parents, and elderly users who prefer voice conversation over dense English text forms.
  - Patients preparing for clinic visits who need a structured symptom summary and nearby doctor options.

---

## 2. Key Implemented Features

- **Hands-Free Multilingual Voice Loop:** Browser `AudioWorklet` + adaptive RMS Voice Activity Detection (`10 s` nudge, `45 s` polite pause, tap-to-interrupt barge-in) → **Sarvam `saaras:v4`** STT (`codemix` for `auto`/`mix`) → **Google Gemini** short spoken response (2–4 sentences, one follow-up question at a time, teach-back for existing prescriptions) → **Sarvam `bulbul:v4-flash`** TTS playback → automatic re-listen.
- **Four Voice Language Modes + Auto-Detect:** Supports `తెలుగు` (`te-IN`), `Tenglish` (`mix` — Gemini outputs Telugu script for natural TTS pronunciation alongside common English medical terms), `हिन्दी` (`hi-IN`), `English` (`en-IN`, Indian-English voice), and `Auto · ఆటో`. *(Note: Voice and text Q&A turns are multilingual; UI menus, consent/privacy modals, and doctor summaries are currently in English.)*
- **Safety-First Deterministic Triage:** Pre-LLM, negation-aware red-flag rule engine (`app/safety.py`) checks the **patient's own words** across 8 emergency categories (chest pain, breathing difficulty, unconsciousness/seizures, stroke signs, severe bleeding, anaphylaxis, poisoning/snakebite, self-harm crisis). Emergencies return country-verified numbers (`app/regions/`) instantly without waiting for or depending on AI:
  - **India (`IN`):** `112` (ERSS) and Tele-MANAS `14416`
  - **United Kingdom (`GB`):** `999`, NHS `111`, Samaritans `116 123`
  - **United States (`US`):** `911`, `988` Lifeline
  - **Other countries (`INTL`):** Instructs calling the local emergency number (never guesses numbers).
- **Nearby Doctor & Hospital Finder:** Triggered naturally in conversation (e.g., *"Guntur lo manchi skin doctor suggest cheyyi"*) or by radius (`10` / `25` / `50` / `100 km`). Uses Google Places API (New) when `GOOGLE_MAPS_API_KEY` is set (ranked by Bayesian-damped rating, review volume, and distance), and falls back cleanly to **OpenStreetMap Nominatim + Google Maps search links** when unconfigured.
- **Structured Doctor Visit Summary:** One-tap `Summary` button extracts a structured JSON summary (`POST /api/summary`) strictly from conversation turns (`main_concern`, `symptoms`, `duration`, `severity`, `existing_conditions`, `current_medicines`, `allergies`, `suggested_specialist`, `questions_for_doctor`) with **Copy** and **Print** actions.
- **Privacy & Anonymous Session Management:** No accounts or passwords. Uses an `HttpOnly`, `SameSite=Lax` cookie whose HMAC-SHA256 digest owns SQLite conversations (`PRAGMA secure_delete = ON`, WAL truncation, deletion ledger). Audio is processed in RAM only and never stored. Includes versioned consent, single-use rotating recovery codes, and one-tap deletion / consent withdrawal (`DELETE /api/me`).

---

## 3. Technology Stack & Architecture

| Layer | Technology |
|---|---|
| **Backend** | Python 3.12, FastAPI `0.165`, Starlette `1.10`, Pydantic v2, Uvicorn |
| **Frontend** | Vanilla HTML, CSS, JavaScript (`AudioContext` + `AudioWorklet` VAD, no build step) |
| **Speech (STT & TTS)** | Sarvam AI (`saaras:v4` STT, `bulbul:v4-flash` TTS) |
| **Conversational AI** | Google Gemini (`google-genai`, primary + automatic fallback on `429`/`503`/`504`/timeouts) |
| **Places & Geocoding** | Google Places API (New) + Geocoding (optional), OpenStreetMap Nominatim fallback |
| **Database & Backups** | SQLite (WAL mode + `secure_delete`), Fernet encrypted backups (`app/admin.py`) |
| **Containerization** | Docker & Docker Compose |

```text
Browser (app/static)                         FastAPI (app/main.py)
  Orb UI + AudioWorklet WAV ──POST /api/turn──► 1. Hear    voice.py   Sarvam saaras:v4 STT (in-memory)
  Text fallback (#typebar)                      2. Safety  safety.py  Pre-LLM red flags -> regional SOS card
  Emergency / Doctor cards                      3. Think   agent.py   Gemini + find_doctors (doctors.py)
  Unlocked <audio> playback ◄──JSON + MP3 b64── 4. Speak   voice.py   Sarvam bulbul:v4-flash TTS
                                                5. Store   store.py   SQLite (HMAC device id + text turns)
```

---

## 4. Prerequisites

- **Docker Desktop / Docker Engine** with Docker Compose (`docker compose`), **or**
- **Python 3.12+** (for local virtual environment execution).
- Optional for live AI & voice:
  - **Sarvam AI API key** (`SARVAM_API_KEY`)
  - **Google Gemini API key** (`GEMINI_API_KEY`)
  - **Google Maps API key** (`GOOGLE_MAPS_API_KEY`, optional)

---

## 5. Setup & Startup (Fresh Clone)

### Option A: Docker Compose (Recommended)

1. **Clone the repository:**
   ```bash
   git clone https://github.com/DANDU-PRANEETHA/MediMitra.git
   cd MediMitra
   ```

2. **Create `.env` from `.env.example` (optional for key-free startup; required for live AI/voice):**
   ```bash
   cp .env.example .env
   ```
   Open `.env` and fill in `SARVAM_API_KEY` and `GEMINI_API_KEY`.  
   *(Never commit `.env` — it is listed in `.gitignore`.)*

3. **Build and start the container:**
   ```bash
   docker compose up --build
   ```

4. **Open the application:**
   - Default URL: **http://localhost:8080**
   - Health check endpoint: **http://localhost:8080/healthz** → `{"status":"ok"}`

#### Configurable Host Port (`HOST_PORT`)
The container always listens internally on port `8080`. If host port `8080` is already in use on your machine (for example, by Jenkins or another local service), set `HOST_PORT` in `.env`:
```env
HOST_PORT=8081
```
Then restart Compose (`docker compose up -d`) and open **http://localhost:8081**.

### Option B: Local Python Virtual Environment

```bash
python3.12 -m venv .venv
# Linux / macOS:
.venv/bin/pip install -r requirements.lock
cp .env.example .env
.venv/bin/uvicorn app.main:app --port 8010
```
On Windows PowerShell, activate `.venv\Scripts\Activate.ps1`, run `pip install -r requirements.lock`, and run `uvicorn app.main:app --port 8010`, then open **http://127.0.0.1:8010**.

---

## 6. Environment Variables

All settings are documented with comments in [.env.example](.env.example). Never commit real API keys.

| Variable | Required? | Purpose |
|---|---|---|
| `SARVAM_API_KEY` | For live STT & TTS | Sarvam AI key for speech-to-text (`saaras:v4`) and voice output (`bulbul:v4-flash`) |
| `GEMINI_API_KEY` | For live AI & Summary | Google Gemini key for health conversations and doctor visit summaries |
| `HOST_PORT` | Optional (default `8080`) | Host port mapped to container port `8080` in `docker-compose.yml` |
| `GEMINI_MODEL` | Optional | Primary Gemini model (`.env.example` sets `gemini-3.1-flash-lite`; `config.py` defaults to `gemini-3.5-flash`) |
| `GEMINI_FALLBACK_MODEL` | Optional | Backup Gemini model used automatically on `429`/`503`/`504`/timeouts |
| `GOOGLE_MAPS_API_KEY` | Optional | Enables Google Places API (New) ratings-ranked doctors; falls back to OpenStreetMap without it |
| `GEMINI_PAID_TIER` | Pre-production | Operator attestation that Gemini billing is enabled (`false` by default) |
| `GRIEVANCE_CONTACT` | Pre-production | Privacy/grievance contact displayed in the Privacy Notice modal |

---

## 7. Key-Free / Degraded Mode Behavior

MediMitra Voice boots cleanly **with zero API keys** and **does not fabricate mock AI replies**:

| Feature | Without Keys (`SARVAM_API_KEY` / `GEMINI_API_KEY` unset) |
|---|---|
| **App startup, UI, Consent, History, Recovery codes** | **Works normally** |
| **Deterministic Emergency Detection (`112`/`999`/`911`)** | **Works live** (runs before AI; shows emergency card & numbers) |
| **Location lookup & Nearby Hospitals** | **Works live** via OpenStreetMap Nominatim + Google Maps links (without star ratings) |
| **Non-emergency `/api/turn` (text)** | Returns polite static notice (`"Sorry, I cannot answer right now..."`) — clearly marked as unavailable |
| **Voice STT (`/api/turn` audio) & TTS (`/api/tts`)** | Returns HTTP `503` / `voice_problem` notice (`"Voice is not set up on this server."`) |
| **Doctor Summary (`/api/summary`)** | Returns HTTP `503` (`"The AI assistant is not configured (GEMINI_API_KEY missing)."`) |

---

## 8. Safety, Privacy & Current Limitations

- **Not a Medical Device:** MediMitra never provides a definitive diagnosis or prescribes/modifies medication dosages.
- **Rule-Based Safety Boundaries:** Pre-LLM red-flag detection (`app/safety.py`) is deterministic and negation-aware, but uses a finite phrase list and is not clinically exhaustive.
- **Privacy & Storage:** Audio is never persisted to disk; only text turns, HMAC device IDs, and consent events are stored in SQLite until deleted by the user.
- **Current Known Limitations:**
  - UI chrome, consent/privacy dialogs, and generated Doctor Summaries are currently in English (multilingual support covers voice/text conversational Q&A).
  - Doctor Summary currently supports Copy and Print; spoken TTS read-back and patient edit/confirmation of summary fields are planned on the roadmap.
  - Real-time appointment booking, EHR integration, and automated frontend browser tests are not part of this release.

Additional engineering docs: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/DATA_LIFECYCLE.md](docs/DATA_LIFECYCLE.md), [docs/DECISIONS.md](docs/DECISIONS.md), [docs/OPERATIONS.md](docs/OPERATIONS.md), [docs/STATUS.md](docs/STATUS.md).

---

## 9. Running Tests

All 91 automated backend tests run offline using mocked providers:

```bash
.venv/bin/python -m pytest -q && .venv/bin/ruff check app tests
```

Or via Docker using the built image:
```bash
docker run --rm -v "$(pwd)/tests:/srv/tests:ro" medimitra-voice-app python -m pytest -q -o cache_dir=/tmp/pytest_cache
```

---

## 10. GitHub Repository

- **Submission Repository:** `https://github.com/DANDU-PRANEETHA/MediMitra`
- Built on the `medimitra-voice` codebase while preserving all existing commit history and contributor work.
