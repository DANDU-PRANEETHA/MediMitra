"""Small hardening items found in the whole-system check (12 Dec 2026)."""
import asyncio
import logging
from pathlib import Path

import pytest

from app.agent import HealthAgent
from app.config import Settings

from .conftest import browser, make_settings
from app.main import create_app

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def client(tmp_path):
    return browser(create_app(make_settings(tmp_path)))


def _sid(client):
    return client.post("/api/session", json={"language": "en-IN", "speak": False}).json()["session_id"]


def test_an_emergency_after_a_very_long_message_is_still_caught(client):
    sid = _sid(client)
    text = ("I have been feeling tired and unwell for a long time. " * 60) + "Now my father has severe chest pain."
    assert len(text) > 3000
    r = client.post("/api/turn", data={"session_id": sid, "language": "en-IN", "text": text})
    assert r.status_code == 200 and r.json()["emergency"]


def test_bad_coordinates_never_stop_an_emergency_answer(client):
    sid = _sid(client)
    r = client.post("/api/turn", data={"session_id": sid, "language": "en-IN", "lat": "999", "lng": "-999",
                                       "text": "my father has severe chest pain"})
    assert r.status_code == 200 and r.json()["emergency"]


@pytest.mark.parametrize("lat,lng", [(999, 0), (0, 999), (-91, 0), (0, -181)])
def test_out_of_range_coordinates_are_refused_by_the_search_pages(client, lat, lng):
    assert client.post("/api/doctors", json={"lat": lat, "lng": lng}).status_code == 422
    assert client.post("/api/locate", json={"lat": lat, "lng": lng}).status_code == 422


def test_real_coordinates_still_work_on_the_search_pages(client):
    assert client.post("/api/doctors", json={"lat": 17.4, "lng": 78.4}).status_code != 422


def test_a_gemini_error_is_logged_without_its_text(tmp_path, caplog):
    echoed = "request body had Hyderabad and chest pain"

    class Boom:
        class aio:  # noqa: N801
            class models:  # noqa: N801
                @staticmethod
                async def generate_content(**kw):
                    raise RuntimeError(echoed)

    s = Settings(_env_file=None, gemini_api_key="x" * 30, db_path=str(tmp_path / "a.db"), device_echoed="s" * 40)
    agent = HealthAgent(s, client=Boom())
    with caplog.at_level(logging.WARNING, logger="app.agent"), pytest.raises(Exception):  # noqa: B017, PT011
        asyncio.run(agent._generate([], None))
    assert caplog.records and echoed not in caplog.text and "RuntimeError" in caplog.text


def test_the_microphone_stops_when_the_page_goes_to_the_background():
    js = (ROOT / "app" / "static" / "app.js").read_text()
    assert 'addEventListener("visibilitychange"' in js
    block = js.split('addEventListener("visibilitychange"', 1)[1][:300]
    assert "document.hidden" in block and 'S.state === "listening"' in block and "stopConversation()" in block


def test_tests_and_lint_run_on_every_push_and_pull_request():
    wf = (ROOT / ".github" / "workflows" / "tests.yml").read_text()
    assert "pull_request" in wf and "push" in wf and "pytest" in wf and "ruff check app tests" in wf
    assert "echoeds." not in wf  # CI never needs the real keys
