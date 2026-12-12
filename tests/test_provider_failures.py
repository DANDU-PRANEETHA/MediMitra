"""Provider outages must give a readable message with safe guidance (roadmap E-6). No real network."""
import asyncio

import httpx
import pytest

from app.agent import AgentError, AgentReply
from app.main import create_app
from app.voice import SarvamVoice, VoiceError

from .conftest import browser, make_settings

WAV = {"audio": ("speech.wav", b"RIFF" + b"0" * 100, "audio/wav")}
NUMBERS = ("112", "999", "911", "108")


def setup(tmp_path):
    app = create_app(make_settings(tmp_path, sarvam_api_key="fake-key", gemini_api_key="fake-key"))
    client = browser(app)

    async def speak(text, lang=None):
        return b"mp3"

    app.state.services.voice.speak = speak
    sid = client.post("/api/session", json={"language": "en-IN"}).json()["session_id"]
    return app.state.services, client, sid


def say(client, sid, text=None, files=None, country="IN", language="en-IN"):
    data = {"session_id": sid, "language": language, "country": country}
    if text is not None:
        data["text"] = text
    return client.post("/api/turn", data=data, files=files)


def failing(error):
    async def fail(*a, **k):
        raise error
    return fail


def test_speech_to_text_outage_tells_the_person_what_to_do(tmp_path):
    services, client, sid = setup(tmp_path)
    services.voice.transcribe = failing(VoiceError("Could not reach the voice service.", 502))
    r = say(client, sid, files=WAV)
    assert r.status_code == 502
    assert r.json()["detail"] == "Could not reach the voice service. If this is urgent, call 112 now."


def test_ai_outage_tells_the_person_what_to_do_in_their_language(tmp_path):
    services, client, sid = setup(tmp_path)
    services.agent.reply = failing(AgentError("The AI service is not responding right now.", 502))
    r = say(client, sid, "I have a mild cough", language="te-IN")
    assert r.status_code == 502 and "అత్యవసరమైతే" in r.json()["detail"] and "112" in r.json()["detail"]


def test_unknown_country_gets_no_guessed_number(tmp_path):
    services, client, sid = setup(tmp_path)
    services.voice.transcribe = failing(VoiceError("Could not reach the voice service.", 502))
    detail = say(client, sid, files=WAV, country="FR").json()["detail"]
    assert "your local emergency number" in detail and not any(n in detail for n in NUMBERS)


def test_limit_and_busy_messages_carry_guidance(tmp_path):
    services, client, sid = setup(tmp_path)
    services.limiter.limits = {"turn": (0, 600)}
    r = say(client, sid, "I have a mild cough")
    assert r.status_code == 429 and "Too many" in r.json()["detail"] and "call 112" in r.json()["detail"]


def test_consent_error_text_is_unchanged(tmp_path):
    services, client, sid = setup(tmp_path)
    services.settings.notice_version = "2099-01-01"
    assert say(client, sid, "cough").json()["detail"] == "consent_required"  # the page matches this exact string


def test_map_outage_during_a_tool_call_is_reported_to_the_model(tmp_path):
    services, client, sid = setup(tmp_path)
    seen = {}

    async def agent(history, note, find_doctors):
        seen.update(await find_doctors({"specialty": "dermatologist", "place": "Guntur"}))
        return AgentReply(text="Please try again shortly.")

    services.agent.reply, services.doctors.geocode = agent, failing(httpx.ConnectError("down"))
    r = say(client, sid, "find a skin doctor near Guntur")
    assert r.status_code == 200 and "map service" in seen["error"]


def test_map_outage_on_the_doctor_search_page_is_not_a_crash(tmp_path):
    services, client, _ = setup(tmp_path)
    services.doctors.geocode = failing(httpx.ConnectError("down"))
    r = client.post("/api/doctors", json={"place": "Guntur"})
    assert r.status_code == 502 and "map service" in r.json()["detail"]


def stt(tmp_path, handler, **kw) -> SarvamVoice:
    return SarvamVoice(make_settings(tmp_path, sarvam_api_key="fake-key", **kw),
                       client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))


@pytest.mark.parametrize("error", [httpx.ConnectError, httpx.ConnectTimeout])
def test_speech_to_text_retries_once_when_it_could_not_connect(tmp_path, error):
    calls = []

    def handler(request):
        calls.append(1)
        if len(calls) == 1:
            raise error("no route", request=request)
        return httpx.Response(200, json={"transcript": "hello", "language_code": "en-IN"})

    heard = asyncio.run(stt(tmp_path, handler).transcribe(b"x", "audio/wav", "en-IN"))
    assert heard.text == "hello" and len(calls) == 2


def test_speech_to_text_does_not_retry_a_request_that_was_sent(tmp_path):
    calls = []

    def handler(request):
        calls.append(1)
        raise httpx.ReadTimeout("slow", request=request)  # it may already have been billed

    with pytest.raises(VoiceError) as e:
        asyncio.run(stt(tmp_path, handler).transcribe(b"x", "audio/wav", "en-IN"))
    assert e.value.status == 504 and len(calls) == 1


def test_speech_to_text_has_one_time_budget(tmp_path):
    async def handler(request):
        await asyncio.sleep(5)
        return httpx.Response(200, json={"transcript": "late"})

    with pytest.raises(VoiceError) as e:
        asyncio.run(stt(tmp_path, handler, stt_timeout_s=0.1).transcribe(b"x", "audio/wav", "en-IN"))
    assert e.value.status == 504
