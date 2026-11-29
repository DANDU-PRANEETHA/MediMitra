"""MediMitra Voice: FastAPI app serving the voice assistant UI and API."""
import base64
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.agent import AgentError, HealthAgent
from app.config import Settings, get_settings
from app.doctors import DoctorFinder
from app.safety import check_patient_text
from app.store import Store
from app.voice import SarvamVoice, VoiceError, detect_language

STATIC = Path(__file__).resolve().parent / "static"
LANGS = {"auto", "te-IN", "en-IN", "hi-IN", "mix"}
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


class Services:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.store = Store(settings.db_file)
        self.voice = SarvamVoice(settings)
        self.agent = HealthAgent(settings)
        self.doctors = DoctorFinder(settings)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(title="MediMitra Voice", version="1.0.0")
    app.state.services = Services(settings)

    def svc(request: Request) -> Services:
        return request.app.state.services

    @app.middleware("http")
    async def security_headers(request: Request, call_next):  # type: ignore[no-untyped-def]
        resp = await call_next(request)
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["Permissions-Policy"] = "microphone=(self), geolocation=(self), camera=()"
        if request.url.path == "/" or request.url.path.startswith("/static"):
            resp.headers["Content-Security-Policy"] = (
                "default-src 'self'; img-src 'self' data:; media-src 'self' data: blob:; "
                "style-src 'self' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; "
                "connect-src 'self'; script-src 'self'; frame-ancestors 'none'")
        return resp

    @app.exception_handler(VoiceError)
    async def voice_err(_: Request, e: VoiceError) -> JSONResponse:
        return JSONResponse({"detail": str(e)}, status_code=e.status)

    @app.exception_handler(AgentError)
    async def agent_err(_: Request, e: AgentError) -> JSONResponse:
        return JSONResponse({"detail": str(e)}, status_code=e.status)

    async def tts(s: Services, text: str, lang: str | None = None) -> str | None:
        if not s.settings.voice_ready:
            return None
        try:
            return base64.b64encode(await s.voice.speak(text, lang)).decode()
        except VoiceError:
            return None  # the UI falls back to showing the text

    @app.get("/api/status")
    async def status(s: Services = Depends(svc)) -> dict[str, Any]:
        st = s.settings
        return {"voice_ready": st.voice_ready, "ai_ready": st.ai_ready,
                "maps": "google" if st.maps_ready else "openstreetmap", "model": st.gemini_model,
                "stt_model": st.sarvam_stt_model, "tts_model": st.sarvam_tts_model}

    class SessionIn(BaseModel):
        language: str = "auto"

    @app.post("/api/session")
    async def new_session(body: SessionIn, s: Services = Depends(svc)) -> dict[str, Any]:
        lang = body.language if body.language in LANGS else "auto"
        sid = s.store.create(lang)
        greeting = GREETING[lang]
        s.store.add(sid, "assistant", greeting, "greeting")
        return {"session_id": sid, "language": lang, "greeting": greeting,
                "audio_b64": await tts(s, greeting, "en-IN" if lang == "en-IN" else None), "audio_mime": "audio/mpeg"}

    @app.get("/api/session/{sid}")
    async def get_history(sid: str, s: Services = Depends(svc)) -> dict[str, Any]:
        if not s.store.exists(sid):
            raise HTTPException(404, "Session not found")
        return {"session_id": sid, "turns": s.store.history(sid)}

    @app.delete("/api/session/{sid}")
    async def delete_session(sid: str, s: Services = Depends(svc)) -> dict[str, str]:
        if not s.store.delete(sid):
            raise HTTPException(404, "Session not found")
        return {"status": "deleted"}

    @app.post("/api/turn")
    async def turn(
        session_id: str = Form(...),
        language: str = Form("auto"),
        text: str | None = Form(None),
        lat: float | None = Form(None),
        lng: float | None = Form(None),
        place: str | None = Form(None),
        radius_km: int = Form(25),
        audio: UploadFile | None = File(None),
        s: Services = Depends(svc),
    ) -> dict[str, Any]:
        if not s.store.exists(session_id) and not (s.settings.resume_sessions and s.store.resume(session_id, language)):
            raise HTTPException(404, "Session not found. Please start again.")
        if s.store.count(session_id) >= s.settings.max_turns_per_session:
            raise HTTPException(429, "This conversation is very long. Please start a new one.")
        lang = language if language in LANGS else "auto"

        # 1. Hear: speech-to-text (or typed text).
        heard_lang = None
        if audio is not None:
            data = await audio.read()
            await audio.close()
            tr = await s.voice.transcribe(data, audio.content_type or "audio/wav", lang)
            user_text, heard_lang = tr.text, tr.language
        else:
            user_text = (text or "").strip()[:2000]
            if not user_text:
                raise HTTPException(400, "Please say or type something.")
            heard_lang = detect_language(user_text)
        s.store.add(session_id, "user", user_text)
        reply_lang = {"te-IN": "te-IN", "mix": "te-IN", "hi-IN": "hi-IN", "en-IN": "en-IN"}.get(
            lang, heard_lang if heard_lang in ("te-IN", "hi-IN", "en-IN") else "en-IN")

        doctors: dict[str, Any] | None = None
        emergency: dict[str, Any] | None = None

        async def find_doctors(args: dict[str, Any]) -> dict[str, Any]:
            nonlocal doctors
            c_lat, c_lng, where = lat, lng, "your location"
            p = (args.get("place") or place or "").strip()
            if p and (c_lat is None or args.get("place")):
                g = await s.doctors.geocode(p)
                if g:
                    c_lat, c_lng, where = g
            if c_lat is None or c_lng is None:
                return {"error": "location unknown; ask the person for their town or to tap the location button"}
            res = await s.doctors.search(str(args.get("specialty") or "general physician"), c_lat, c_lng,
                                         int(args.get("radius_km") or radius_km))
            doctors = {**res.to_dict(), "near": where}
            return doctors

        # 2. Safety first: deterministic red flags on the person's own words.
        flag = check_patient_text(user_text)
        if flag:
            reply = flag.message(reply_lang)
            emergency = {"reasons": flag.reasons, "crisis": flag.crisis,
                         "numbers": [{"label": "Call 112", "tel": "112"}, {"label": "Tele MANAS 14416", "tel": "14416"}]
                         if flag.crisis else [{"label": "Call 108 Ambulance", "tel": "108"},
                                              {"label": "Call 112", "tel": "112"}]}
            if not flag.crisis and (lat is not None or place):
                try:
                    await find_doctors({"specialty": "emergency", "radius_km": 20})
                except Exception:  # never let a lookup failure hide the emergency message
                    doctors = None
            s.store.add(session_id, "assistant", reply, "emergency")
        elif not s.settings.ai_ready:
            reply = NOT_READY.get(reply_lang, NOT_READY["en-IN"])
            s.store.add(session_id, "assistant", reply, "notice")
        else:
            # 3. Think: Gemini with the doctor-finder tool.
            history = [{"role": t["role"], "text": t["text"]} for t in s.store.history(session_id)
                       if t["kind"] in ("chat", "greeting", "emergency")]
            loc = (f"Person's location is known (lat {lat:.3f}, lng {lng:.3f}); search radius {radius_km} km."
                   if lat is not None and lng is not None else
                   f"Person said they are in {place}; search radius {radius_km} km." if place else
                   "Person's location is not known yet.")
            note = f"{LANG_NOTE[lang]} {loc}"
            ans = await s.agent.reply(history, note, find_doctors)
            reply = ans.text
            s.store.add(session_id, "assistant", reply)

        # 4. Speak: text-to-speech in the language actually written.
        speak_lang = detect_language(reply, reply_lang)
        return {"transcript": user_text, "heard_language": heard_lang, "reply": reply,
                "reply_language": speak_lang, "audio_b64": await tts(s, reply, speak_lang),
                "audio_mime": "audio/mpeg", "emergency": emergency, "doctors": doctors}

    class DoctorsIn(BaseModel):
        specialty: str = "general physician"
        lat: float | None = None
        lng: float | None = None
        place: str | None = Field(default=None, max_length=120)
        radius_km: int = 25

    @app.post("/api/doctors")
    async def doctors(body: DoctorsIn, s: Services = Depends(svc)) -> dict[str, Any]:
        lat, lng, where = body.lat, body.lng, "your location"
        if (lat is None or lng is None) and body.place:
            g = await s.doctors.geocode(body.place)
            if not g:
                raise HTTPException(404, "Could not find that place.")
            lat, lng, where = g
        if lat is None or lng is None:
            raise HTTPException(400, "Share your location or type a town name.")
        res = await s.doctors.search(body.specialty, lat, lng, body.radius_km)
        return {**res.to_dict(), "near": where}

    class SummaryIn(BaseModel):
        session_id: str

    @app.post("/api/summary")
    async def summary(body: SummaryIn, s: Services = Depends(svc)) -> dict[str, Any]:
        if not s.store.exists(body.session_id):
            raise HTTPException(404, "Session not found")
        hist = [{"role": t["role"], "text": t["text"]} for t in s.store.history(body.session_id)
                if t["kind"] in ("chat", "emergency")]
        if not any(t["role"] == "user" for t in hist):
            raise HTTPException(400, "Talk to MediMitra first, then make a summary.")
        return await s.agent.summarize(hist)

    class TtsIn(BaseModel):
        text: str = Field(min_length=1, max_length=2400)

    @app.post("/api/tts")
    async def speak(body: TtsIn, s: Services = Depends(svc)) -> Response:
        return Response(await s.voice.speak(body.text), media_type="audio/mpeg")

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(STATIC / "index.html")

    return app


app = create_app()
