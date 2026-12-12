"""MediMitra Voice: FastAPI app serving the voice assistant UI and API."""
import asyncio
import base64
import hashlib
import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx
from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.agent import AgentError, HealthAgent
from app.config import Settings, get_settings
from app.doctors import DoctorFinder
from app.identity import (COOKIE, COOKIE_MAX_AGE, code_hash, device_hash, load_secret, new_recovery_code, new_token,
                          normalize_code, valid_token)
from app.languages import UI_CODES, table as language_table
from app.limits import RateLimiter
from app.readiness import blockers, production_ready
from app.regions import LISTINGS_NOTE, all_regions, get_region
from app.safety import check_patient_text, reply_demands_urgent_action, urgent_line
from app.store import Store
from app.voice import SarvamVoice, VoiceError, detect_language, wav_seconds

log = logging.getLogger("medimitra.api")
STATIC = Path(__file__).resolve().parent / "static"
LANGS = set(UI_CODES)
LANG_NOTE = {
    "te-IN": "Reply in Telugu (Telugu script).",
    "en-IN": "Reply in simple English.",
    "hi-IN": "Reply in Hindi (Devanagari).",
    "mix": "Reply in a natural Telugu-English mix: Telugu words in Telugu script, never romanised.",
    "auto": "Reply in the language the person just used.",
}
GREETING = {
    "te-IN": "నమస్కారం, నేను మెడిమిత్ర. మీ ఆరోగ్యం గురించి ఏ సందేహం ఉన్నా అడగండి.",
    "mix": "నమస్కారం, నేను MediMitra. మీ health గురించి ఏ doubt ఉన్నా అడగండి.",
    "hi-IN": "नमस्ते, मैं मेडिमित्र हूँ। अपनी सेहत से जुड़ा कोई भी सवाल पूछिए।",
    "en-IN": "Hello, I am MediMitra. Ask me anything about your health.",
    "auto": "నమస్కారం, నేను MediMitra. Telugu లో గానీ English లో గానీ మీ health doubt అడగండి.",
}
NOT_READY = {
    "te-IN": "క్షమించండి, ఇప్పుడు నేను సమాధానం ఇవ్వలేకపోతున్నాను. కొద్దిసేపటి తర్వాత మళ్ళీ ప్రయత్నించండి.",
    "en-IN": "Sorry, I cannot answer right now. Please try again in a little while.",
}
TOO_MANY = "Too many requests. Please wait a few minutes and try again."
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
SMALL_BODY = 64 * 1024
MAX_CHECKED_CHARS = 10_000  # typed text the emergency check reads; the AI and the saved copy keep the first 2,000


def anon(value: str) -> str:
    """Short one-way tag for logs (abuse monitoring without storing IPs)."""
    return hashlib.sha256(value.encode()).hexdigest()[:10]


def reply_language(chosen: str, heard: str | None = None) -> str:
    """Language for a fixed server message: the person's choice, else what was heard, else English."""
    return {"te-IN": "te-IN", "mix": "te-IN", "hi-IN": "hi-IN", "en-IN": "en-IN"}.get(
        chosen, heard if heard in ("te-IN", "hi-IN", "en-IN") else "en-IN")


def with_guidance(request: Request, detail: str) -> str:
    """Append the "if this is urgent" line that /api/turn leaves on the request."""
    return f"{detail} {getattr(request.state, 'urgent', '')}".strip()


MAP_DOWN = "The map service could not be reached. Try again shortly."
MAP_ERRORS = (httpx.HTTPError, ValueError, KeyError)
RECENT_TURNS = 6  # an emergency card stays for about three more exchanges


class Services:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.secret = load_secret(settings.device_secret, settings.data_dir / ".device_secret")
        self.store = Store(settings.db_file)
        self.voice = SarvamVoice(settings)
        self.agent = HealthAgent(settings)
        self.doctors = DoctorFinder(settings)
        self.limiter = RateLimiter()
        self.turn_slots = asyncio.Semaphore(settings.max_concurrent_turns)
        self.busy_devices: set[str] = set()


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    @asynccontextmanager
    async def lifespan(_: FastAPI):  # type: ignore[no-untyped-def]
        yield
        await app.state.services.voice.aclose()

    app = FastAPI(title="MediMitra Voice", version="1.1.0", docs_url=None, redoc_url=None, openapi_url=None,
                  lifespan=lifespan)
    app.state.services = Services(settings)
    for b in blockers(settings):
        log.warning("NOT production-ready: %s", b)

    def svc(request: Request) -> Services:
        return request.app.state.services

    # ---------- request guards ----------
    @app.middleware("http")
    async def guards(request: Request, call_next):  # type: ignore[no-untyped-def]
        path = request.url.path
        if path.startswith("/api/"):
            # Size limits before reading the body.
            limit_bytes = settings.max_audio_bytes + SMALL_BODY if path == "/api/turn" else SMALL_BODY
            # A body must declare a valid Content-Length (browsers always do for fetch); chunked or malformed bodies
            # would otherwise bypass this check and stream unbounded data into the multipart parser.
            raw_len = request.headers.get("content-length")
            if request.method not in SAFE_METHODS and (raw_len is None or "transfer-encoding" in request.headers):
                if raw_len is None and "transfer-encoding" not in request.headers:
                    raw_len = "0"  # bodiless POST/DELETE
                else:
                    return JSONResponse({"detail": "Request body needs a Content-Length."}, status_code=411)
            try:
                length = int(raw_len or 0)
            except ValueError:
                length = -1
            if length < 0:
                return JSONResponse({"detail": "Invalid Content-Length."}, status_code=400)
            if length > limit_bytes:
                return JSONResponse({"detail": "That request is too large."}, status_code=413)
            # CSRF: state-changing calls must come from this page (custom header + same origin).
            if request.method not in SAFE_METHODS:
                origin = request.headers.get("origin")
                own = f"{request.url.scheme}://{request.headers.get('host', '')}"
                if request.headers.get("x-medimitra") != "1" or (origin and origin != own):
                    return JSONResponse({"detail": "Request blocked (cross-site)."}, status_code=403)
        resp = await call_next(request)
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["Permissions-Policy"] = "microphone=(self), geolocation=(self), camera=()"
        if path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
        if path == "/" or path.startswith("/static"):
            # Revalidate every time: a cached older script would not match what the server now expects of the page.
            resp.headers["Cache-Control"] = "no-cache"
            resp.headers["Content-Security-Policy"] = (
                "default-src 'self'; img-src 'self' data:; media-src 'self' data: blob:; "
                "style-src 'self'; font-src 'self'; "
                "connect-src 'self'; script-src 'self'; frame-ancestors 'none'; form-action 'self'")
        if request.url.scheme == "https":
            resp.headers["Strict-Transport-Security"] = "max-age=31536000"
        return resp

    def set_identity_cookie(request: Request, response: Response, token: str) -> None:
        response.set_cookie(COOKIE, token, max_age=COOKIE_MAX_AGE, httponly=True, samesite="lax", path="/",
                            secure=request.url.scheme == "https")

    def device(request: Request, response: Response, s: Services = Depends(svc)) -> str:
        """Anonymous browser identity from the HttpOnly cookie; created on first visit, refreshed on every call."""
        token = request.cookies.get(COOKIE)
        if not valid_token(token):
            token = new_token()
        set_identity_cookie(request, response, token)
        return device_hash(s.secret, token)

    def consented(dev: str = Depends(device), s: Services = Depends(svc)) -> str:
        if s.store.consent(dev) != s.settings.notice_version:
            raise HTTPException(403, "consent_required")
        return dev

    def within_limit(s: Services, request: Request, bucket: str) -> bool:
        client = request.client.host if request.client else "unknown"
        if s.limiter.allow(bucket, client):
            return True
        log.warning("rate limit hit: bucket=%s client=%s", bucket, anon(client))
        return False

    def limit(bucket: str):  # type: ignore[no-untyped-def]
        def check(request: Request, s: Services = Depends(svc)) -> None:
            if not within_limit(s, request, bucket):
                raise HTTPException(429, TOO_MANY)
        return Depends(check)

    @app.exception_handler(VoiceError)
    async def voice_err(request: Request, e: VoiceError) -> JSONResponse:
        log.warning("voice error on %s: %s (%s)", request.url.path, e, e.status)
        return JSONResponse({"detail": with_guidance(request, str(e))}, status_code=e.status)

    @app.exception_handler(AgentError)
    async def agent_err(request: Request, e: AgentError) -> JSONResponse:
        return JSONResponse({"detail": with_guidance(request, str(e))}, status_code=e.status)

    @app.exception_handler(Exception)
    async def unexpected_err(request: Request, e: Exception) -> JSONResponse:
        log.error("unexpected error on %s: %s", request.url.path, type(e).__name__)  # the type only, never the content
        return JSONResponse({"detail": with_guidance(request, "Something went wrong on our side. Please try again.")},
                            status_code=500, headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"})

    @app.exception_handler(HTTPException)
    async def http_err(request: Request, e: HTTPException) -> Response:
        if e.status_code in (429, 503):  # turned away by a limit or a busy server
            e = HTTPException(e.status_code, with_guidance(request, e.detail), e.headers)
        return await http_exception_handler(request, e)

    def pick_voice(voice: str) -> dict[str, str]:
        """The voice choice as keyword arguments: only "male" or "female" are accepted, anything else means none."""
        return {"voice": voice} if voice in ("male", "female") else {}

    async def tts(s: Services, text: str, lang: str | None = None, voice: str = "") -> tuple[str | None, str | None]:
        """Returns (audio_b64, problem). On failure the UI shows the text and says the voice is unavailable."""
        if not s.settings.voice_ready:
            return None, "Voice is not set up on this server."
        try:
            return base64.b64encode(await s.voice.speak(text, lang, **pick_voice(voice))).decode(), None
        except VoiceError as e:
            log.warning("tts failed (%s): %s", lang, e)
            return None, str(e)
        except Exception as e:  # an odd provider reply must not cost the person the written answer
            log.warning("tts failed (%s): %s", lang, type(e).__name__)
            return None, "Voice is unavailable right now."

    # ---------- status, identity, consent, recovery ----------
    @app.get("/api/status")
    async def status(s: Services = Depends(svc)) -> dict[str, Any]:
        st = s.settings
        return {"voice_ready": st.voice_ready, "ai_ready": st.ai_ready,
                "maps": "google" if st.maps_ready else "openstreetmap", "model": st.gemini_model,
                "stt_model": st.sarvam_stt_model, "tts_model": st.sarvam_tts_model,
                "regions": all_regions(), "languages": language_table(),
                "production_ready": production_ready(st), "privacy_contact_set": bool(st.grievance_contact.strip())}

    @app.get("/api/regions")
    async def regions() -> dict[str, Any]:
        """Emergency and support contacts per country. Needs no AI service, consent or cookie."""
        return {"regions": all_regions()}

    class LocateIn(BaseModel):
        lat: float | None = Field(default=None, ge=-90, le=90)
        lng: float | None = Field(default=None, ge=-180, le=180)
        query: str | None = Field(default=None, max_length=120)
        country: str = Field(default="", max_length=4)

    @app.post("/api/locate")
    async def locate(body: LocateIn, s: Services = Depends(svc), _dev: str = Depends(consented),
                     _: None = limit("locate")) -> dict[str, Any]:
        """GPS -> country/area ("detected"), or a typed town/postcode -> coordinates/country ("manual")."""
        try:
            if body.lat is not None and body.lng is not None:
                g = await s.doctors.reverse(body.lat, body.lng)
            elif body.query and body.query.strip():
                g = await s.doctors.geocode(body.query, body.country)
            else:
                raise HTTPException(400, "Share your location or type a town, city or postcode.")
        except httpx.HTTPError as e:
            raise HTTPException(502, "The map service could not be reached. Try again or choose your country.") from e
        if not g:
            raise HTTPException(404, "We could not find that place. Check the spelling, or try a nearby town or "
                                     "a postcode.")
        region = get_region(g.country)
        return {"status": "detected" if g.kind == "gps" else "manual", "lat": g.lat, "lng": g.lng,
                "label": g.label, "country": g.country, "region": region.code,
                "supported": region.configured,
                "message": None if region.configured else
                ("We do not have verified emergency numbers for this country yet. In an emergency call your "
                 "local emergency number.")}

    @app.get("/api/me")
    async def me(request: Request, s: Services = Depends(svc), dev: str = Depends(device)) -> dict[str, Any]:
        consented = s.store.consent(dev) == s.settings.notice_version
        if not consented:  # the page shows the notice whenever consent is missing (recorded once per version)
            s.store.consent_event(dev, "notice_presented", s.settings.notice_version)
        return {"consented": consented,
                "notice_version": s.settings.notice_version, "grievance_contact": s.settings.grievance_contact,
                "has_recovery_code": s.store.has_recovery(dev),
                "backup_retention_days": s.settings.backup_retention_days, "conversations": len(s.store.list(dev)),
                "secure_cookie": request.url.scheme == "https", "host": request.headers.get("host", "")}

    class ConsentIn(BaseModel):
        version: str = Field(max_length=40)

    @app.post("/api/consent")
    async def give_consent(body: ConsentIn, s: Services = Depends(svc), dev: str = Depends(device),
                           _: None = limit("consent")) -> dict[str, str]:
        if body.version != s.settings.notice_version:
            raise HTTPException(409, "The privacy notice has changed. Please reload and read it again.")
        s.store.set_consent(dev, body.version)
        return {"status": "ok"}

    @app.delete("/api/me")
    async def forget_me(request: Request, response: Response, s: Services = Depends(svc),
                        dev: str = Depends(device)) -> dict[str, Any]:
        """Withdraw consent: delete every conversation of this browser and start a fresh identity."""
        n = s.store.forget_device(dev, keep_audit=s.settings.consent_audit_after_withdrawal)
        set_identity_cookie(request, response, new_token())
        return {"deleted_conversations": n}

    @app.post("/api/recovery-code")
    async def make_recovery_code(s: Services = Depends(svc), dev: str = Depends(consented),
                                 _: None = limit("recovery")) -> dict[str, str]:
        code = new_recovery_code()
        s.store.set_recovery(dev, code_hash(s.secret, code))  # replaces any older code
        return {"code": code}

    class RecoverIn(BaseModel):
        code: str = Field(max_length=64)

    @app.post("/api/recover")
    async def recover(body: RecoverIn, request: Request, response: Response, s: Services = Depends(svc),
                      dev: str = Depends(device), _: None = limit("recover")) -> dict[str, Any]:
        if not normalize_code(body.code):
            raise HTTPException(400, "That does not look like a recovery code.")
        old = s.store.take_recovery(code_hash(s.secret, body.code))
        if not old:
            raise HTTPException(404, "That recovery code is not valid. Check it and try again.")
        # Move the recovered history AND this browser's own conversations to a brand-new identity, then issue a
        # new recovery code: the used code stops working and any other browser still holding the old identity
        # loses access (recovery moves history; it is not account sync).
        token = new_token()
        new = device_hash(s.secret, token)
        s.store.move_device(old, new)
        s.store.move_device(dev, new)
        code = new_recovery_code()
        s.store.set_recovery(new, code_hash(s.secret, code))
        set_identity_cookie(request, response, token)
        return {"conversations": len(s.store.list(new)), "new_code": code}

    @app.post("/api/signout")
    async def sign_out(request: Request, response: Response, s: Services = Depends(svc),
                       dev: str = Depends(device)) -> dict[str, str]:
        """Disconnect this browser (e.g. a shared computer). Needs a recovery code so history is not orphaned."""
        if not s.store.has_recovery(dev) and s.store.list(dev):
            raise HTTPException(409, "Create a recovery code first, or delete your conversations.")
        set_identity_cookie(request, response, new_token())
        return {"status": "signed_out"}

    # ---------- conversations ----------
    class SessionIn(BaseModel):
        language: str = "auto"
        speak: bool = True  # False when a question is already waiting: no greeting audio to make or wait for
        voice: str = ""  # "female" or "male"; anything else is ignored

    @app.post("/api/session")
    async def new_session(body: SessionIn, s: Services = Depends(svc), dev: str = Depends(consented),
                          _: None = limit("session")) -> dict[str, Any]:
        lang = body.language if body.language in LANGS else "auto"
        sid = s.store.create(lang, dev)
        greeting = GREETING[lang]
        s.store.add(sid, "assistant", greeting, "greeting")
        audio, problem = None, None
        if body.speak:
            audio, problem = await tts(s, greeting, "en-IN" if lang == "en-IN" else None, body.voice)
        return {"session_id": sid, "language": lang, "greeting": greeting,
                "audio_b64": audio, "audio_mime": "audio/mpeg", "voice_problem": problem}

    @app.get("/api/sessions")
    async def list_sessions(s: Services = Depends(svc), dev: str = Depends(device)) -> dict[str, Any]:
        return {"sessions": s.store.list(dev)}

    @app.delete("/api/sessions")
    async def delete_all(confirm: str = "", s: Services = Depends(svc), dev: str = Depends(device)) -> dict[str, Any]:
        if confirm != "delete-all":
            raise HTTPException(400, "Confirmation missing.")
        return {"deleted": s.store.delete_all(dev)}

    @app.get("/api/session/{sid}")
    async def get_history(sid: str, s: Services = Depends(svc), dev: str = Depends(device)) -> dict[str, Any]:
        if not s.store.owned(sid, dev):
            raise HTTPException(404, "Session not found")
        return {"session_id": sid, "turns": s.store.history(sid)}

    class RenameIn(BaseModel):
        title: str = Field(min_length=1, max_length=80)

    @app.patch("/api/session/{sid}")
    async def rename_session(sid: str, body: RenameIn, s: Services = Depends(svc),
                             dev: str = Depends(device)) -> dict[str, str]:
        title = " ".join(body.title.split())
        if not title or not s.store.rename(sid, dev, title):
            raise HTTPException(404, "Session not found")
        return {"title": title}

    @app.delete("/api/session/{sid}")
    async def delete_session(sid: str, s: Services = Depends(svc), dev: str = Depends(device)) -> dict[str, str]:
        if not s.store.delete(sid, dev):
            raise HTTPException(404, "Session not found")
        return {"status": "deleted"}

    # ---------- one conversational turn ----------
    @app.post("/api/turn")
    async def turn(
        request: Request,
        session_id: str = Form(...),
        language: str = Form("auto"),
        text: str | None = Form(None),
        lat: float | None = Form(None),
        lng: float | None = Form(None),
        place: str | None = Form(None, max_length=120),
        radius_km: int = Form(25),
        country: str = Form("", max_length=4),
        voice: str = Form(""),
        audio: UploadFile | None = File(None),
        s: Services = Depends(svc),
        dev: str = Depends(consented),
    ) -> dict[str, Any]:
        request.state.urgent = urgent_line(reply_language(language), get_region(country))
        # The rate limit is applied here, not as a dependency, so that a used-up limit cannot block a typed emergency.
        allowed = within_limit(s, request, "turn")
        known = s.store.owned(session_id, dev) or (
            allowed and s.settings.resume_sessions and not s.store.exists(session_id)
            and s.store.resume(session_id, language, dev))
        if not known:
            if not allowed:
                raise HTTPException(429, TOO_MANY)
            raise HTTPException(404, "Session not found. Please start again.")
        full = s.store.count(session_id) >= s.settings.max_turns_per_session
        # A typed emergency skips the caps and the queue. Over a limit it is still answered, but nothing is saved and no
        # paid service is called. Speech cannot be checked before it is transcribed, so it stays behind the limits.
        if audio is None and check_patient_text((text or "").strip()[:MAX_CHECKED_CHARS]):
            return await _turn(s, session_id, language, text, lat, lng, place, radius_km, None, country, voice=voice,
                               extras=allowed and not full)
        if not allowed:
            raise HTTPException(429, TOO_MANY)
        if full:
            raise HTTPException(429, "This conversation is very long. Please start a new one.")
        if dev in s.busy_devices:
            raise HTTPException(429, "Please wait for the current answer to finish.")
        s.busy_devices.add(dev)  # claimed before any await, so two parallel requests cannot both pass the check
        try:
            await asyncio.wait_for(s.turn_slots.acquire(), timeout=20)
        except TimeoutError as e:
            s.busy_devices.discard(dev)
            raise HTTPException(503, "MediMitra is busy right now. Please try again in a moment.") from e
        try:
            return await _turn(s, session_id, language, text, lat, lng, place, radius_km, audio, country, voice=voice)
        finally:
            s.busy_devices.discard(dev)
            s.turn_slots.release()

    async def _turn(s: Services, session_id: str, language: str, text: str | None, lat: float | None,
                    lng: float | None, place: str | None, radius_km: int, audio: UploadFile | None,
                    country: str = "", extras: bool = True, voice: str = "") -> dict[str, Any]:
        """`extras=False` (only for an over-limit emergency): no saving, and no offer of hospital search or voice."""
        lang = language if language in LANGS else "auto"
        region = get_region(country)
        if lat is None or lng is None or not (-90 <= lat <= 90 and -180 <= lng <= 180):
            lat = lng = None  # also catches NaN: its comparisons are false
        started = time.perf_counter()
        stt_ms = llm_ms = tts_ms = None  # milliseconds per stage; None when a stage did not run

        def since(t: float) -> int:
            return round((time.perf_counter() - t) * 1000)

        # 1. Hear: speech-to-text (or typed text). Audio stays in memory and is discarded after transcription.
        heard_lang = None
        if audio is not None:
            data = await audio.read(s.settings.max_audio_bytes + 1)
            await audio.close()
            if len(data) > s.settings.max_audio_bytes:
                raise HTTPException(413, "That recording is too long. Please keep each question under 30 seconds.")
            secs = wav_seconds(data)
            if secs is not None and secs > s.settings.max_audio_seconds:
                raise HTTPException(413, "That recording is too long. Please keep each question under 30 seconds.")
            t = time.perf_counter()
            tr = await s.voice.transcribe(data, audio.content_type or "audio/wav", lang)
            stt_ms = since(t)
            del data
            user_text, heard_lang = tr.text, tr.language
        else:
            typed = (text or "").strip()
            user_text = typed[:2000]
            if not user_text:
                raise HTTPException(400, "Please say or type something.")
            heard_lang = detect_language(user_text)
        # Safety first: deterministic red flags on the person's own words, before anything is saved or sent to the AI.
        flag = check_patient_text(typed[:MAX_CHECKED_CHARS] if audio is None else user_text)

        def save(role: str, said: str, kind: str = "chat") -> None:
            if not extras:
                return
            try:
                s.store.add(session_id, role, said, kind)
            except Exception as e:
                if not flag:
                    raise
                log.error("emergency turn not saved: %s", type(e).__name__)  # a full disk must not hide the reply

        save("user", user_text)
        reply_lang = reply_language(lang, heard_lang)

        doctors: dict[str, Any] | None = None
        emergency: dict[str, Any] | None = None

        async def find_doctors(args: dict[str, Any]) -> dict[str, Any]:
            nonlocal doctors
            c_lat, c_lng, where, cc = lat, lng, "your location", region.code
            p = (args.get("place") or place or "").strip()
            if p and (c_lat is None or args.get("place")):
                try:
                    g = await s.doctors.geocode(p, region.code)
                except MAP_ERRORS as e:
                    log.warning("geocode failed: %s", type(e).__name__)  # the type only: the message may hold the place
                    return {"error": MAP_DOWN}
                if g:
                    c_lat, c_lng, where, cc = g.lat, g.lng, g.label, g.country
                else:
                    return {"error": f"could not find the place '{p}'; ask for a nearby town, city or postcode"}
            if c_lat is None or c_lng is None:
                return {"error": "location unknown; ask the person for their town, city or postcode, or to set "
                                 "location"}
            specialty = str(args.get("specialty") or "general physician")
            try:
                res = await s.doctors.search(specialty, c_lat, c_lng, int(args.get("radius_km") or radius_km),
                                             country=cc)
            except MAP_ERRORS as e:
                log.warning("doctor search failed: %s", type(e).__name__)  # the answer is still given, without a list
                return {"error": MAP_DOWN}
            doctors = {**res.to_dict(), "near": where}
            if "emergency" in specialty.lower() or "hospital" in specialty.lower():
                doctors["note"] = (LISTINGS_NOTE + " " + (doctors.get("note") or "")).strip()
            return doctors

        # 2. Safety: the emergency reply works without any AI service and is sent at once. The page fetches the voice
        # (/api/tts) and nearby hospitals (/api/doctors) afterwards, so neither can delay or hide the numbers.
        if flag:
            reply = flag.message(reply_lang, region)
            emergency = {"reasons": flag.reasons, "crisis": flag.crisis, "region": region.code,
                         "numbers": region.crisis_buttons() if flag.crisis else region.emergency_buttons(),
                         "speak": extras and s.settings.voice_ready,
                         "find_hospitals": bool(extras and not flag.crisis and (lat is not None or place))}
            save("assistant", reply, "emergency")
        elif not s.settings.ai_ready:
            reply = NOT_READY.get(reply_lang, NOT_READY["en-IN"])
            save("assistant", reply, "notice")
        else:
            # 3. Think: Gemini with the doctor-finder tool.
            rows = [t for t in s.store.history(session_id) if t["kind"] in ("chat", "greeting", "emergency")]
            history = [{"role": t["role"], "text": t["text"]} for t in rows]
            # No coordinates in the prompt: the search reads them from the request, so the model never needs them.
            loc = (f"Person's location is known; search radius {radius_km} km."
                   if lat is not None and lng is not None else
                   f"Person said they are in {place}; search radius {radius_km} km." if place else
                   "Person's location is not known yet.")
            note = f"{LANG_NOTE[lang]} {loc} {region.prompt_note()}"
            t = time.perf_counter()
            ans = await s.agent.reply(history, note, find_doctors)
            llm_ms = since(t)
            reply = ans.text
            # Second layer: the model's own level, or an unconditional order in its answer, may ADD the card; and a card
            # shown in the last few messages stays. Nothing here can remove or soften the phrase-list check above.
            why = ""
            if s.settings.safety_second_layer:
                if ans.level == "emergency":
                    why = "The assistant judged this urgent"
                elif reply_demands_urgent_action(reply):
                    why = "The answer advises urgent help"
            prior = rows[:-1]
            card_at = next((i for i in range(len(prior) - 1, max(len(prior) - RECENT_TURNS, 0) - 1, -1)
                            if prior[i]["kind"] == "emergency"), None)
            # A reminder after a crisis stays the gentle crisis card, with the helplines, not a plain emergency card.
            then = check_patient_text(prior[card_at - 1]["text"]) if card_at else None
            crisis = bool(then and then.crisis and not why)
            if why or card_at is not None:
                emergency = {"reasons": [why or "An emergency came up earlier in this conversation"], "crisis": crisis,
                             "region": region.code,
                             "numbers": region.crisis_buttons() if crisis else region.emergency_buttons(),
                             "speak": False, "find_hospitals": bool(extras and why and (lat is not None or place)),
                             "reminder": not why}
            save("assistant", reply, "emergency" if why else "chat")

        # 4. Speak: text-to-speech in the language actually written.
        speak_lang = detect_language(reply, reply_lang)
        if flag:
            audio_out, problem = None, None if emergency["speak"] else "Voice is unavailable right now."
        else:
            t = time.perf_counter()
            audio_out, problem = await tts(s, reply, speak_lang, voice)
            tts_ms = since(t)
        timings = {"stt_ms": stt_ms, "llm_ms": llm_ms, "tts_ms": tts_ms, "total_ms": since(started)}
        log.info("turn timing %s", " ".join(f"{k}={v}" for k, v in timings.items()))  # numbers only, never content
        return {"transcript": user_text, "heard_language": heard_lang, "reply": reply,
                "reply_language": speak_lang, "audio_b64": audio_out, "voice_problem": problem,
                "audio_mime": "audio/mpeg", "emergency": emergency, "doctors": doctors, "timings": timings}

    # ---------- doctors, summary, tts ----------
    class DoctorsIn(BaseModel):
        specialty: str = Field(default="general physician", max_length=80)
        lat: float | None = Field(default=None, ge=-90, le=90)
        lng: float | None = Field(default=None, ge=-180, le=180)
        place: str | None = Field(default=None, max_length=120)
        radius_km: int = 25
        country: str = Field(default="", max_length=4)

    @app.post("/api/doctors")
    async def doctors(body: DoctorsIn, s: Services = Depends(svc), _dev: str = Depends(consented),
                      _: None = limit("doctors")) -> dict[str, Any]:
        lat, lng, where, cc = body.lat, body.lng, "your location", get_region(body.country).code
        if (lat is None or lng is None) and body.place:
            try:
                g = await s.doctors.geocode(body.place, cc)
            except MAP_ERRORS as e:
                raise HTTPException(502, MAP_DOWN) from e
            if not g:
                raise HTTPException(404, "We could not find that place. Try a nearby town, city or postcode.")
            lat, lng, where, cc = g.lat, g.lng, g.label, g.country
        if lat is None or lng is None:
            raise HTTPException(400, "Share your location or type a town, city or postcode.")
        try:
            res = await s.doctors.search(body.specialty, lat, lng, body.radius_km, country=cc)
        except MAP_ERRORS as e:
            raise HTTPException(502, MAP_DOWN) from e
        out = {**res.to_dict(), "near": where}
        if "emergency" in body.specialty.lower() or "hospital" in body.specialty.lower():
            out["note"] = (LISTINGS_NOTE + " " + (out.get("note") or "")).strip()
        return out

    class SummaryIn(BaseModel):
        session_id: str

    @app.post("/api/summary")
    async def summary(body: SummaryIn, s: Services = Depends(svc), dev: str = Depends(device),
                      _: None = limit("summary")) -> dict[str, Any]:
        if not s.store.owned(body.session_id, dev):
            raise HTTPException(404, "Session not found")
        hist = [{"role": t["role"], "text": t["text"]} for t in s.store.history(body.session_id)
                if t["kind"] in ("chat", "emergency")]
        if not any(t["role"] == "user" for t in hist):
            raise HTTPException(400, "Talk to MediMitra first, then make a summary.")
        return await s.agent.summarize(hist)

    class TtsIn(BaseModel):
        text: str = Field(min_length=1, max_length=600)
        voice: str = ""

    @app.post("/api/tts")
    async def speak(body: TtsIn, s: Services = Depends(svc), _dev: str = Depends(consented),
                    _: None = limit("tts")) -> Response:
        return Response(await s.voice.speak(body.text, **pick_voice(body.voice)), media_type="audio/mpeg")

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(STATIC / "index.html")

    return app


def __getattr__(name: str) -> FastAPI:
    """Build `app.main:app` on first use, so merely importing this module (tests, tools) opens no database."""
    if name != "app":
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    globals()["app"] = create_app()
    return globals()["app"]
