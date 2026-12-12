"""A person can choose the Telugu voice: female (Pooja, default) or male (Tarun). Offline: no provider is called."""
import asyncio
import json

import httpx
import pytest

from app.agent import AgentReply
from app.main import create_app
from app.voice import SarvamVoice

from .conftest import browser, make_settings

SENTENCE = "నమస్కారం"


@pytest.fixture
def speaker_sent(tmp_path):
    """Returns a function giving the speaker that the voice layer puts in the request to Sarvam."""
    def run(voice_arg, language="te-IN"):
        seen = {}

        def handler(request: httpx.Request) -> httpx.Response:
            seen.update(json.loads(request.content))
            return httpx.Response(200, json={"audios": ["bW1w"]})

        voice = SarvamVoice(make_settings(tmp_path, sarvam_api_key="fake-key"),
                            httpx.AsyncClient(transport=httpx.MockTransport(handler)))
        extra = {} if voice_arg is None else {"voice": voice_arg}
        asyncio.run(voice.speak(SENTENCE, language, **extra))
        return seen["speaker"]
    return run


def test_female_is_the_default_telugu_voice(speaker_sent):
    assert speaker_sent(None) == "pooja_te_conversation"


def test_the_male_voice_is_tarun(speaker_sent):
    assert speaker_sent("male") == "tarun_te_narration"


def test_the_female_choice_is_pooja(speaker_sent):
    assert speaker_sent("female") == "pooja_te_conversation"


@pytest.mark.parametrize("odd", ["", "robot", "kavitha_te_narration", "MALE; drop table"])
def test_anything_else_falls_back_to_the_default_voice(speaker_sent, odd):
    assert speaker_sent(odd) == "pooja_te_conversation"


def test_the_choice_does_not_change_an_english_voice(speaker_sent):
    assert speaker_sent("male", "en-IN") == "simran_en_customer"


@pytest.fixture
def setup(tmp_path):
    app = create_app(make_settings(tmp_path, sarvam_api_key="fake-key", gemini_api_key="fake-key"))
    services, client = app.state.services, browser(app)
    asked = []

    async def speak(text, lang=None, **kw):
        asked.append(kw.get("voice"))
        return b"mp3"

    async def reply(history, note, find_doctors):
        return AgentReply(text="Rest and drink water.")

    services.voice.speak, services.agent.reply = speak, reply
    sid = client.post("/api/session", json={"language": "te-IN", "speak": False}).json()["session_id"]
    return client, sid, asked


def test_a_typed_turn_passes_the_chosen_voice_to_speech(setup):
    client, sid, asked = setup
    client.post("/api/turn", data={"session_id": sid, "language": "te-IN", "text": "I have a cough", "voice": "male"})
    assert asked == ["male"]


def test_a_turn_without_a_choice_asks_for_no_particular_voice(setup):
    client, sid, asked = setup
    client.post("/api/turn", data={"session_id": sid, "language": "te-IN", "text": "I have a cough"})
    assert asked == [None]


def test_an_unknown_choice_is_dropped_before_it_reaches_speech(setup):
    client, sid, asked = setup
    client.post("/api/turn", data={"session_id": sid, "language": "te-IN", "text": "I have a cough", "voice": "x" * 50})
    assert asked == [None]


def test_the_voice_endpoint_and_greeting_honour_the_choice(setup):
    client, _sid, asked = setup
    assert client.post("/api/tts", json={"text": "hello", "voice": "male"}).status_code == 200
    client.post("/api/session", json={"language": "te-IN", "voice": "male"})
    assert asked == ["male", "male"]
