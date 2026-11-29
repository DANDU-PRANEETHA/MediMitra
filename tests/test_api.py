def test_status_and_health_without_keys(client):
    assert client.get("/healthz").json() == {"status": "ok"}
    st = client.get("/api/status").json()
    assert st["voice_ready"] is False and st["ai_ready"] is False and st["maps"] == "openstreetmap"


def test_index_has_security_headers(client):
    r = client.get("/")
    assert r.status_code == 200 and "MediMitra" in r.text
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert r.headers["x-content-type-options"] == "nosniff"


def new_session(client, lang="en-IN"):
    r = client.post("/api/session", json={"language": lang})
    assert r.status_code == 200
    return r.json()["session_id"]


def test_session_lifecycle(client):
    sid = new_session(client)
    turns = client.get(f"/api/session/{sid}").json()["turns"]
    assert turns[0]["kind"] == "greeting"
    assert client.delete(f"/api/session/{sid}").status_code == 200
    assert client.get(f"/api/session/{sid}").status_code == 404


def test_emergency_works_with_no_ai_key(client):
    sid = new_session(client)
    r = client.post("/api/turn", data={"session_id": sid, "text": "my mother has chest pain and cannot breathe"})
    body = r.json()
    assert r.status_code == 200 and body["emergency"]
    assert {"tel": "108", "label": "Call 108 Ambulance"} in body["emergency"]["numbers"]
    assert "108" in body["reply"]


def test_non_emergency_without_ai_key_gives_polite_notice(client):
    sid = new_session(client)
    r = client.post("/api/turn", data={"session_id": sid, "text": "what is a normal sugar level"})
    assert r.status_code == 200 and r.json()["emergency"] is None and "Sorry" in r.json()["reply"]


def test_turn_rejects_unknown_session_and_empty_text(client):
    assert client.post("/api/turn", data={"session_id": "nope", "text": "hi"}).status_code == 404
    sid = new_session(client)
    assert client.post("/api/turn", data={"session_id": sid, "text": "   "}).status_code == 400


def test_summary_needs_a_user_turn(client):
    sid = new_session(client)
    assert client.post("/api/summary", json={"session_id": sid}).status_code == 400


def test_doctors_endpoint_needs_location(client):
    assert client.post("/api/doctors", json={"specialty": "ent"}).status_code == 400


def test_tts_without_key_is_clear_error(client):
    r = client.post("/api/tts", json={"text": "hello"})
    assert r.status_code >= 500 or r.status_code == 503


def test_resume_lets_a_turn_continue_on_a_fresh_instance(tmp_path):
    from fastapi.testclient import TestClient

    from app.main import create_app
    from tests.conftest import make_settings
    c = TestClient(create_app(make_settings(tmp_path, resume_sessions=True)))
    r = c.post("/api/turn", data={"session_id": "a" * 32, "text": "chest pain"})
    assert r.status_code == 200 and r.json()["emergency"]
    assert c.post("/api/turn", data={"session_id": "../etc", "text": "hi"}).status_code == 404
