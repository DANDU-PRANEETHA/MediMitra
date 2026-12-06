"""Nothing may stand between a flagged emergency and the reply (roadmap E-2). Providers are fakes."""
import asyncio
import sqlite3

import pytest

from app.main import create_app
from app.voice import Transcript

from .conftest import browser, make_settings

WAV = {"audio": ("speech.wav", b"RIFF" + b"0" * 100, "audio/wav")}


class Everyone(set):
    def __contains__(self, item) -> bool:
        return True


def setup(tmp_path, **kw):
    """App with a Sarvam key set and the paid calls replaced by counters."""
    app = create_app(make_settings(tmp_path, sarvam_api_key="fake-key", **kw))
    client = browser(app)
    services = app.state.services
    calls = {"tts": 0, "search": 0}

    async def speak(text, lang=None):
        calls["tts"] += 1
        return b"mp3"

    async def search(*a, **k):
        calls["search"] += 1
        raise RuntimeError("hospital search is down")

    services.voice.speak, services.doctors.search = speak, search
    sid = client.post("/api/session", json={"language": "en-IN"}).json()["session_id"]
    calls["tts"] = 0
    return services, client, sid, calls


def say(client, sid, text=None, files=None, **extra):
    data = {"session_id": sid, "language": "en-IN", "country": "IN", **extra}
    if text is not None:
        data["text"] = text
    return client.post("/api/turn", data=data, files=files)


def assert_emergency(r):
    assert r.status_code == 200, r.text
    assert r.json()["emergency"]["numbers"][0]["tel"] == "112" and "112" in r.json()["reply"]


def saved(client, sid):
    return [t["text"] for t in client.get(f"/api/session/{sid}").json()["turns"]]


def test_within_limits_the_emergency_is_saved_and_spoken(tmp_path):
    _, client, sid, calls = setup(tmp_path)
    r = say(client, sid, "chest pain", lat="16.3", lng="80.4")
    assert_emergency(r)
    assert r.json()["audio_b64"] and calls == {"tts": 1, "search": 1}
    assert "chest pain" in saved(client, sid)


@pytest.mark.parametrize("gate", ["rate limit", "question cap"])
def test_typed_emergency_passes_a_used_up_limit_without_paid_calls(tmp_path, gate):
    services, client, sid, calls = setup(tmp_path, **({"max_turns_per_session": 0} if gate == "question cap" else {}))
    if gate == "rate limit":
        services.limiter.limits = {"turn": (0, 600)}
    assert_emergency(say(client, sid, "chest pain", lat="16.3", lng="80.4"))
    assert calls == {"tts": 0, "search": 0}
    assert "chest pain" not in saved(client, sid)  # the cap also bounds what an over-limit caller can store


def test_typed_emergency_does_not_queue_for_a_slot_or_an_earlier_turn(tmp_path):
    services, client, sid, _ = setup(tmp_path)
    services.turn_slots = asyncio.Semaphore(0)
    services.busy_devices = Everyone()
    assert_emergency(say(client, sid, "chest pain"))


@pytest.mark.parametrize("spoken", [False, True])
def test_a_failed_save_never_hides_the_emergency(tmp_path, spoken):
    services, client, sid, _ = setup(tmp_path)

    def disk_full(*a, **k):
        raise sqlite3.OperationalError("database or disk is full")

    async def heard(*a, **k):
        return Transcript("chest pain", "en-IN")

    services.store.add, services.voice.transcribe = disk_full, heard
    assert_emergency(say(client, sid, files=WAV) if spoken else say(client, sid, "chest pain"))


def test_a_crashing_voice_provider_never_hides_the_emergency(tmp_path):
    services, client, sid, _ = setup(tmp_path)

    async def broken(*a, **k):
        raise ValueError("unreadable provider response")

    services.voice.speak = broken
    r = say(client, sid, "chest pain")
    assert_emergency(r)
    assert r.json()["audio_b64"] is None and r.json()["voice_problem"]


def test_consent_and_ownership_are_still_required(tmp_path):
    services, client, sid, _ = setup(tmp_path)
    assert say(client, "0" * 32, "chest pain").status_code == 404
    services.settings.notice_version = "2099-01-01"
    assert say(client, sid, "chest pain").status_code == 403


def test_non_emergencies_are_still_limited(tmp_path):
    services, client, sid, calls = setup(tmp_path)
    services.limiter.limits = {"turn": (0, 600)}
    assert say(client, sid, "I have a mild cough").status_code == 429
    assert calls == {"tts": 0, "search": 0}
