"""Latency groundwork (roadmap L-1): one reused voice connection, and per-stage timings with no content in them."""
import asyncio
import logging

import httpx

from app.agent import AgentReply
from app.main import create_app
from app.voice import SarvamVoice, Transcript

from .conftest import browser, make_settings

WAV = {"audio": ("speech.wav", b"RIFF" + b"0" * 100, "audio/wav")}
HEARD = "my knee has been aching since monday"


def fakes(tmp_path):
    app = create_app(make_settings(tmp_path, sarvam_api_key="fake-key", gemini_api_key="fake-key"))
    services, client = app.state.services, browser(app)

    async def transcribe(data, ctype, lang):
        return Transcript(text=HEARD, language="en-IN")

    async def speak(text, lang=None):
        return b"mp3"

    async def reply(history, note, find_doctors):
        return AgentReply(text="Rest it and see a doctor if it worsens.")

    services.voice.transcribe, services.voice.speak, services.agent.reply = transcribe, speak, reply
    sid = client.post("/api/session", json={"language": "en-IN"}).json()["session_id"]
    return client, sid


def counting_client(monkeypatch):
    """Replace httpx.AsyncClient by one that counts how often it is built and never touches the network."""
    made = []
    real = httpx.AsyncClient

    def handler(request):
        return httpx.Response(200, json={"audios": ["bXAz"]})

    class Counting(real):
        def __init__(self, *a, **k):
            made.append(1)
            super().__init__(*a, **{**k, "transport": httpx.MockTransport(handler)})

    monkeypatch.setattr(httpx, "AsyncClient", Counting)
    return made


def test_voice_calls_share_one_connection(tmp_path, monkeypatch):
    made = counting_client(monkeypatch)
    voice = SarvamVoice(make_settings(tmp_path, sarvam_api_key="fake-key"))

    async def three_calls():
        for _ in range(3):
            await voice.speak("hello")

    asyncio.run(three_calls())
    assert len(made) == 1


def test_a_new_event_loop_gets_its_own_connection(tmp_path, monkeypatch):
    made = counting_client(monkeypatch)
    voice = SarvamVoice(make_settings(tmp_path, sarvam_api_key="fake-key"))
    asyncio.run(voice.speak("hello"))
    asyncio.run(voice.speak("hello"))  # a client bound to the first, closed loop would fail here
    assert len(made) == 2


def test_a_spoken_turn_reports_every_stage(tmp_path):
    client, sid = fakes(tmp_path)
    t = client.post("/api/turn", data={"session_id": sid}, files=WAV).json()["timings"]
    assert set(t) == {"stt_ms", "llm_ms", "tts_ms", "total_ms"}
    assert all(isinstance(v, int) and v >= 0 for v in t.values())
    assert t["total_ms"] >= max(t["stt_ms"], t["llm_ms"], t["tts_ms"])


def test_a_typed_turn_has_no_speech_stage(tmp_path):
    client, sid = fakes(tmp_path)
    t = client.post("/api/turn", data={"session_id": sid, "text": HEARD}).json()["timings"]
    assert t["stt_ms"] is None and isinstance(t["llm_ms"], int) and isinstance(t["tts_ms"], int)


def test_an_emergency_reports_no_model_or_voice_stage(tmp_path):
    client, sid = fakes(tmp_path)
    t = client.post("/api/turn", data={"session_id": sid, "text": "severe chest pain"}).json()["timings"]
    assert t["llm_ms"] is None and t["tts_ms"] is None and isinstance(t["total_ms"], int)


def test_the_timing_log_line_holds_numbers_only(tmp_path, caplog):
    client, sid = fakes(tmp_path)
    with caplog.at_level(logging.INFO, logger="medimitra.api"):
        client.post("/api/turn", data={"session_id": sid}, files=WAV)
    lines = [r.getMessage() for r in caplog.records if "timing" in r.getMessage()]
    assert len(lines) == 1 and "total_ms" in lines[0]
    assert "knee" not in caplog.text and "doctor" not in caplog.text and sid not in caplog.text
