"""Audit step 4 (docs/AUDIT_AND_PLAN.md): a failing hospital search must not cost the person their answer, and the
model must not be handed exact coordinates (roadmap P-1). No real network."""
import httpx

from app.agent import AgentReply

from .test_provider_failures import failing, setup


def test_search_outage_inside_a_turn_returns_a_tool_error_not_a_crash(tmp_path):
    services, client, sid = setup(tmp_path)
    seen = {}

    async def agent(history, note, find_doctors):
        seen.update(await find_doctors({"specialty": "dermatologist"}))
        return AgentReply(text="I could not look up doctors just now. Please try again shortly.")

    services.agent.reply, services.doctors.search = agent, failing(httpx.ConnectError("down"))
    r = client.post("/api/turn", data={"session_id": sid, "language": "en-IN", "text": "skin doctor please",
                                       "lat": "16.3067", "lng": "80.4365", "country": "IN"})
    assert r.status_code == 200 and "map service" in seen["error"]


def test_search_outage_on_the_doctor_page_is_a_clear_502(tmp_path):
    services, client, _ = setup(tmp_path)
    services.doctors.search = failing(httpx.ConnectError("down"))
    r = client.post("/api/doctors", json={"lat": 16.3067, "lng": 80.4365})
    assert r.status_code == 502 and "map service" in r.json()["detail"]


def test_the_model_is_not_given_exact_coordinates(tmp_path):
    services, client, sid = setup(tmp_path)
    notes = []

    async def agent(history, note, find_doctors):
        notes.append(note)
        return AgentReply(text="Rest and drink water.")

    services.agent.reply = agent
    client.post("/api/turn", data={"session_id": sid, "language": "en-IN", "text": "I have a mild cough",
                                   "lat": "16.30671", "lng": "80.43654", "country": "IN"})
    assert notes and "16.3" not in notes[0] and "80.4" not in notes[0]
    assert "location is known" in notes[0]


def test_an_unexpected_error_still_gives_readable_guidance_with_the_emergency_number(tmp_path):
    from fastapi.testclient import TestClient

    from .conftest import HDR

    services, client, sid = setup(tmp_path)
    services.agent.reply = failing(RuntimeError("surprise"))
    quiet = TestClient(client.app, headers=HDR, raise_server_exceptions=False)
    quiet.cookies.update(client.cookies)
    r = quiet.post("/api/turn", data={"session_id": sid, "language": "en-IN", "text": "I have a cough",
                                      "country": "IN"})
    assert r.status_code == 500
    assert "112" in r.json()["detail"] and "surprise" not in r.text
