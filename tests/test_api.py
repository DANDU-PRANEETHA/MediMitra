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


def test_emergency_works_with_no_ai_key_and_uses_the_country(client):
    sid = new_session(client)
    expect = {"IN": ("112", "Call 112"), "GB": ("999", "Call 999"), "US": ("911", "Call 911")}
    for cc, (num, label) in expect.items():
        r = client.post("/api/turn", data={"session_id": sid, "country": cc,
                                           "text": "my mother has chest pain and cannot breathe"})
        body = r.json()
        assert r.status_code == 200 and body["emergency"]["region"] == cc
        assert body["emergency"]["numbers"] == [{"label": label, "tel": num, "kind": "emergency"}]
        assert num in body["reply"] and "cannot call" in body["reply"]


def test_unknown_country_never_gets_a_guessed_number(client):
    import re
    sid = new_session(client)
    for cc in ("", "FR", "ZZ", "INTL"):
        body = client.post("/api/turn", data={"session_id": sid, "country": cc, "text": "he fainted"}).json()
        assert body["emergency"]["numbers"] == [] and body["emergency"]["region"] == "INTL"
        assert "local emergency number" in body["reply"] and not re.search(r"\d{3}", body["reply"])


def test_crisis_lines_per_country(client):
    sid = new_session(client)
    tels = {cc: [n["tel"] for n in client.post("/api/turn", data={
        "session_id": sid, "country": cc, "text": "I want to end my life"}).json()["emergency"]["numbers"]]
        for cc in ("IN", "GB", "US", "")}
    assert tels == {"IN": ["14416", "112"], "GB": ["116123", "999"], "US": ["988", "911"], "": []}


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
    from app.main import create_app
    from tests.conftest import browser, make_settings
    c = browser(create_app(make_settings(tmp_path, resume_sessions=True)))
    r = c.post("/api/turn", data={"session_id": "a" * 32, "text": "chest pain"})
    assert r.status_code == 200 and r.json()["emergency"]
    assert c.post("/api/turn", data={"session_id": "../etc", "text": "hi"}).status_code == 404


def ask(client, sid, text="what is a normal sugar level"):
    return client.post("/api/turn", data={"session_id": sid, "text": text})


def test_conversations_are_listed_newest_first_and_survive_new_chat(client):
    a = new_session(client)
    ask(client, a, "first question about fever")
    b = new_session(client)  # "New chat"
    ask(client, b, "second question about cough")
    new_session(client)  # an empty chat is not listed
    items = client.get("/api/sessions").json()["sessions"]
    assert [i["id"] for i in items] == [b, a]
    assert items[1]["title"] == "first question about fever" and items[1]["questions"] == 1
    assert len(client.get(f"/api/session/{a}").json()["turns"]) == 3  # greeting, question, notice


def test_other_browser_cannot_read_use_rename_or_delete_a_conversation(app, client):
    from tests.conftest import browser
    sid = new_session(client)
    ask(client, sid)
    other = browser(app)
    assert other.get(f"/api/session/{sid}").status_code == 404
    assert other.delete(f"/api/session/{sid}").status_code == 404
    assert other.patch(f"/api/session/{sid}", json={"title": "x"}).status_code == 404
    assert other.post("/api/turn", data={"session_id": sid, "text": "hi"}).status_code == 404
    assert other.post("/api/summary", json={"session_id": sid}).status_code == 404
    assert other.get("/api/sessions").json()["sessions"] == []
    assert other.delete("/api/sessions?confirm=delete-all").json() == {"deleted": 0}
    assert client.get(f"/api/session/{sid}").status_code == 200


def test_voice_problem_is_reported_instead_of_silent(client):
    sid = new_session(client)
    body = ask(client, sid, "chest pain").json()
    assert body["audio_b64"] is None and body["voice_problem"]


def test_rate_limit_returns_429(client):
    svc = client.app.state.services
    svc.limiter.limits = {"session": (2, 600)}
    assert client.post("/api/session", json={}).status_code == 200
    assert client.post("/api/session", json={}).status_code == 200
    r = client.post("/api/session", json={})
    assert r.status_code == 429 and "Too many" in r.json()["detail"]


def test_old_database_is_migrated(tmp_path):
    import sqlite3

    from app.store import Store
    db = tmp_path / "old.db"
    con = sqlite3.connect(db)
    con.executescript("CREATE TABLE sessions (id TEXT PRIMARY KEY, language TEXT NOT NULL, created_at TEXT NOT NULL);"
                      "INSERT INTO sessions VALUES ('" + "a" * 32 + "', 'auto', '2026-01-01');")
    con.close()
    store = Store(db)
    assert store.exists("a" * 32) and not store.owned("a" * 32, "d" * 32)  # legacy rows belong to nobody
    sid = store.create("auto", "d" * 32)
    store.add(sid, "user", "hello")
    assert store.list("d" * 32)[0]["title"] == "hello"


# ---------- anonymous identity ----------
def test_identity_cookie_is_httponly_lax_long_lived_and_not_in_body(app):
    from tests.conftest import browser
    c = browser(app, consent=False)
    r = c.get("/api/me")
    sc = r.headers["set-cookie"]
    assert sc.startswith("mm_id=") and "HttpOnly" in sc and "SameSite=lax" in sc and "Path=/" in sc
    assert "Max-Age=34560000" in sc and "Secure" not in sc  # plain http in tests
    token = c.cookies.get("mm_id")
    assert token and token not in r.text  # never exposed to page JavaScript
    https = browser(app, consent=False, base_url="https://testserver")
    assert "Secure" in https.get("/api/me").headers["set-cookie"]


def test_identity_survives_reload_and_db_stores_only_a_hash(app, client, settings):
    import sqlite3
    sid = new_session(client)
    ask(client, sid)
    token = client.cookies.get("mm_id")
    assert client.get("/api/sessions").json()["sessions"][0]["id"] == sid  # "refresh": same cookie
    db = sqlite3.connect(settings.db_file)
    owners = [r[0] for r in db.execute("SELECT device_id FROM sessions")]
    assert owners and token not in owners and all(len(o) == 64 for o in owners)
    dump = "\n".join(db.iterdump())
    assert token not in dump


def test_tampered_cookie_gets_a_fresh_identity(app, client):
    from tests.conftest import HDR
    from fastapi.testclient import TestClient
    sid = new_session(client)
    ask(client, sid)
    forged = TestClient(app, headers=HDR, cookies={"mm_id": "x" * 43})
    assert forged.get("/api/sessions").json()["sessions"] == []
    assert forged.get(f"/api/session/{sid}").status_code == 404


def test_csrf_needs_custom_header_and_same_origin(app, client):
    from fastapi.testclient import TestClient
    sid = new_session(client)
    raw = TestClient(app, cookies=dict(client.cookies))
    assert raw.delete(f"/api/session/{sid}").status_code == 403  # no X-MediMitra header
    assert raw.post("/api/session", json={}).status_code == 403
    evil = {"X-MediMitra": "1", "Origin": "https://evil.example"}
    assert raw.delete(f"/api/session/{sid}", headers=evil).status_code == 403
    assert client.get(f"/api/session/{sid}").status_code == 200  # still there
    same = {"X-MediMitra": "1", "Origin": "http://testserver"}
    assert raw.delete(f"/api/session/{sid}", headers=same).status_code == 200


def test_consent_is_required_for_ai_features_but_not_for_emergency_numbers(app):
    from tests.conftest import browser
    c = browser(app, consent=False)
    assert c.get("/api/me").json()["consented"] is False
    regions = {r["code"]: r for r in c.get("/api/regions").json()["regions"]}
    assert [x["number"] for x in regions["IN"]["resources"]] == ["112", "14416"]
    assert regions["INTL"]["resources"] == [] and regions["INTL"]["configured"] is False
    r = c.post("/api/session", json={})
    assert r.status_code == 403 and r.json()["detail"] == "consent_required"
    assert c.post("/api/consent", json={"version": "old"}).status_code == 409
    v = c.get("/api/me").json()["notice_version"]
    assert c.post("/api/consent", json={"version": v}).status_code == 200
    assert c.post("/api/session", json={}).status_code == 200
    assert "local emergency number" in c.get("/").text  # footer fallback before any script runs


# ---------- conversations: rename, delete all, withdraw ----------
def test_rename_and_delete_all(client):
    a, b = new_session(client), new_session(client)
    ask(client, a, "fever")
    ask(client, b, "cough")
    r = client.patch(f"/api/session/{a}", json={"title": "  Fever   in July "})
    assert r.status_code == 200 and r.json()["title"] == "Fever in July"
    assert client.patch(f"/api/session/{a}", json={"title": ""}).status_code == 422
    assert client.patch(f"/api/session/{a}", json={"title": "x" * 81}).status_code == 422
    titles = {s["title"] for s in client.get("/api/sessions").json()["sessions"]}
    assert titles == {"Fever in July", "cough"}
    assert client.delete("/api/sessions").status_code == 400  # needs explicit confirmation
    assert client.delete("/api/sessions?confirm=delete-all").json() == {"deleted": 2}
    assert client.get("/api/sessions").json()["sessions"] == []
    assert client.get(f"/api/session/{a}").status_code == 404


def test_delete_cascades_to_messages_and_is_ledgered(client, settings):
    import sqlite3

    from app.ledger import sid_hash
    sid = new_session(client)
    ask(client, sid, "my private symptom text")
    client.delete(f"/api/session/{sid}")
    db = sqlite3.connect(settings.db_file)
    assert db.execute("SELECT COUNT(*) FROM turns WHERE session_id=?", (sid,)).fetchone()[0] == 0
    assert db.execute("PRAGMA secure_delete").fetchone()[0] in (0, 1)
    ledger = (settings.data_dir / "deletions.jsonl").read_text()
    assert sid_hash(sid) in ledger and sid not in ledger
    raw = settings.db_file.read_bytes() + (settings.db_file.parent / (settings.db_file.name + "-wal")).read_bytes() \
        if (settings.db_file.parent / (settings.db_file.name + "-wal")).exists() else settings.db_file.read_bytes()
    assert b"my private symptom text" not in raw  # secure_delete + WAL checkpoint


def test_withdraw_consent_deletes_everything_and_rotates_identity(client):
    sid = new_session(client)
    ask(client, sid)
    client.post("/api/recovery-code")
    old = client.cookies.get("mm_id")
    r = client.delete("/api/me")
    assert r.status_code == 200 and r.json()["deleted_conversations"] == 1
    assert client.cookies.get("mm_id") != old
    me = client.get("/api/me").json()
    assert me["consented"] is False and me["has_recovery_code"] is False and me["conversations"] == 0


def test_no_age_based_expiry(client, settings):
    import sqlite3
    sid = new_session(client)
    ask(client, sid)
    db = sqlite3.connect(settings.db_file)
    db.execute("UPDATE sessions SET created_at='2020-01-01T00:00:00+00:00', updated_at='2020-01-01T00:00:00+00:00'")
    db.commit()
    from app.main import create_app
    from tests.conftest import HDR
    from fastapi.testclient import TestClient
    restarted = TestClient(create_app(settings), headers=HDR, cookies=dict(client.cookies))
    assert [s["id"] for s in restarted.get("/api/sessions").json()["sessions"]] == [sid]


# ---------- recovery codes ----------
def test_recovery_moves_history_rotates_code_and_is_single_use(app, client, settings):
    import sqlite3

    from tests.conftest import browser
    sid = new_session(client)
    ask(client, sid, "remember this")
    code = client.post("/api/recovery-code").json()["code"]
    db = sqlite3.connect(settings.db_file)
    assert code not in "\n".join(db.iterdump()) and code.replace("-", "") not in "\n".join(db.iterdump())

    phone = browser(app)  # e.g. cookies were cleared, or another browser
    mine = new_session(phone)
    ask(phone, mine, "new browser question")
    r = phone.post("/api/recover", json={"code": code.lower().replace("-", " ")})
    assert r.status_code == 200 and r.json()["conversations"] == 2
    new_code = r.json()["new_code"]
    assert new_code != code
    assert {s["id"] for s in phone.get("/api/sessions").json()["sessions"]} == {sid, mine}
    assert phone.post("/api/recover", json={"code": code}).status_code == 404  # used code is dead
    assert client.get("/api/sessions").json()["sessions"] == []  # old cookie no longer has access
    assert client.get(f"/api/session/{sid}").status_code == 404


def test_recovery_rejects_junk_and_is_rate_limited(client):
    assert client.post("/api/recover", json={"code": "hello"}).status_code == 400
    statuses = [client.post("/api/recover", json={"code": "ABCDEFG-HJKMNPQ-RSTVWXY"}).status_code for _ in range(7)]
    assert statuses[:4] == [404] * 4 and statuses[-1] == 429


def test_signout_requires_recovery_code_when_history_exists(client):
    sid = new_session(client)
    ask(client, sid)
    assert client.post("/api/signout").status_code == 409
    code = client.post("/api/recovery-code").json()["code"]
    old = client.cookies.get("mm_id")
    assert client.post("/api/signout").status_code == 200 and client.cookies.get("mm_id") != old
    assert client.get("/api/sessions").json()["sessions"] == []
    v = client.get("/api/me").json()["notice_version"]
    client.post("/api/consent", json={"version": v})
    assert client.post("/api/recover", json={"code": code}).json()["conversations"] == 1


# ---------- abuse and spend limits ----------
def test_oversized_request_is_rejected_before_reading(client):
    sid = new_session(client)
    big = b"0" * 1_400_000
    r = client.post("/api/turn", data={"session_id": sid}, files={"audio": ("a.wav", big, "audio/wav")})
    assert r.status_code == 413
    assert client.post("/api/consent", content=b"x" * 70_000,
                       headers={"Content-Type": "application/json"}).status_code == 413


def test_chunked_or_bad_length_bodies_are_refused(client):
    def gen():
        yield b"--x\r\n" * 10
    r = client.post("/api/turn", content=gen(), headers={"Content-Type": "multipart/form-data; boundary=x"})
    assert r.status_code == 411
    r = client.post("/api/consent", content=b"{}", headers={"Content-Type": "application/json", "Content-Length": "-5"})
    assert r.status_code in (400, 411)
    assert client.post("/api/signout").status_code == 200  # a POST without a body still works


def test_long_wav_is_rejected_by_duration(client):
    import struct
    sid = new_session(client)
    rate, secs = 8000, 40
    data = b"\0\0" * rate * secs
    hdr = b"RIFF" + struct.pack("<I", 36 + len(data)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, rate,
                                                                                  rate * 2, 2, 16)
    wav = hdr + b"data" + struct.pack("<I", len(data)) + data
    r = client.post("/api/turn", data={"session_id": sid}, files={"audio": ("a.wav", wav, "audio/wav")})
    assert r.status_code == 413


def test_one_turn_at_a_time_per_browser(app, client):
    sid = new_session(client)
    svc = app.state.services
    from app.identity import device_hash
    svc.busy_devices.add(device_hash(svc.secret, client.cookies.get("mm_id")))
    assert ask(client, sid).status_code == 429


def test_api_responses_are_not_cached(client):
    assert client.get("/api/sessions").headers["cache-control"] == "no-store"


# ---------- operator tools ----------
def test_encrypted_backup_restore_does_not_resurrect_deleted(app, client, settings):
    from app import admin
    keep, gone = new_session(client), new_session(client)
    ask(client, keep, "keep me")
    ask(client, gone, "delete me later")
    admin.genkey(settings)
    path = admin.backup(settings)
    assert b"delete me later" not in path.read_bytes() and b"SQLite format" not in path.read_bytes()
    client.delete(f"/api/session/{gone}")
    out = admin.restore(settings, path)
    assert out["re_deleted_from_backup"] == 1
    from app.store import Store
    st = Store(settings.db_file)
    assert st.exists(keep) and not st.exists(gone)


def test_orphans_are_hidden_preserved_and_adoptable(app, client, settings, capsys):
    import sqlite3

    from app import admin
    from tests.conftest import browser
    db = sqlite3.connect(settings.db_file)
    db.execute("INSERT INTO sessions (id, language, created_at, updated_at, title) "
               "VALUES (?, 'auto', '2026-01-01', '2026-01-01', 'legacy')", ("c" * 32,))
    db.execute("INSERT INTO turns (session_id, role, text, created_at) VALUES (?, 'user', 'legacy', '2026-01-01')",
               ("c" * 32,))
    db.commit()
    stranger = browser(app)
    assert stranger.get("/api/sessions").json()["sessions"] == []
    assert stranger.get(f"/api/session/{'c' * 32}").status_code == 404
    assert stranger.post("/api/turn", data={"session_id": "c" * 32, "text": "hi"}).status_code == 404
    # Encrypted export for the owner's decision: unreadable without the key, decrypts to the orphan only.
    import json

    from cryptography.fernet import Fernet
    settings.backup_key = Fernet.generate_key().decode()
    out, n = admin.export_orphans(settings)
    blob = out.read_bytes()
    assert n == 1 and b"legacy" not in blob and oct(out.stat().st_mode)[-3:] == "600"
    data = json.loads(Fernet(settings.backup_key.encode()).decrypt(blob))
    assert [c["id"] for c in data["conversations"]] == ["c" * 32]
    assert stranger.get("/api/sessions").json()["sessions"] == []  # export changes nothing
    admin.main(["adopt", "c" * 32, "--yes"], settings)
    code = capsys.readouterr().out.strip().splitlines()[-1].strip()
    assert stranger.post("/api/recover", json={"code": code}).json()["conversations"] == 1


def test_every_emergency_resource_is_sourced_and_dated():
    from app.regions import REGIONS
    for r in REGIONS.values():
        assert r.emergency() is not None
        for x in r.resources:
            assert x.country == r.code and x.source.startswith("https://") and x.verified == "2026-11-29"
            assert x.scope and x.purpose and x.number.isdigit()
            if x.kind != "emergency":
                assert x.not_for  # every helpline says what it is not for


def test_locate_reports_detected_manual_unsupported_and_failed(client):
    from app.doctors import GeoResult
    svc = client.app.state.services

    async def rev(lat, lng):
        return GeoResult(lat, lng, "Leeds, England", "GB", "gps")

    async def geo(q, hint=""):
        return {"Paris": GeoResult(48.85, 2.35, "Paris, France", "FR", "place")}.get(q)
    svc.doctors.reverse, svc.doctors.geocode = rev, geo
    r = client.post("/api/locate", json={"lat": 53.8, "lng": -1.55}).json()
    assert (r["status"], r["region"], r["supported"]) == ("detected", "GB", True)
    r = client.post("/api/locate", json={"query": "Paris"}).json()
    assert (r["status"], r["region"], r["supported"]) == ("manual", "INTL", False) and "local emergency" in r["message"]
    assert client.post("/api/locate", json={"query": "Nowhereville"}).status_code == 404
    assert client.post("/api/locate", json={}).status_code == 400


def test_database_file_is_owner_only(settings, client):
    import stat
    new_session(client)
    from app.store import Store
    Store(settings.db_file)
    assert stat.S_IMODE(settings.db_file.stat().st_mode) == 0o600


def test_backup_with_missing_or_bad_key_fails_cleanly(settings):
    import pytest

    from app import admin
    with pytest.raises(SystemExit, match="No backup key"):
        admin.backup(settings)
    kf = admin.key_file(settings)
    kf.parent.mkdir(parents=True)
    kf.write_bytes(b"not-a-key")
    with pytest.raises(SystemExit, match="not a valid key"):
        admin.backup(settings)
    settings.backup_key_file = str(settings.backup_dir) + "/k"
    with pytest.raises(SystemExit, match="inside the backup folder"):
        admin.backup(settings)


def test_genkey_backup_restore_round_trip_keeps_key_apart(settings, client):
    import stat

    from app import admin
    sid = new_session(client)
    ask(client, sid)
    msg = admin.genkey(settings)
    kf = admin.key_file(settings)
    assert stat.S_IMODE(kf.stat().st_mode) == 0o600 and "not shown" in msg
    assert kf.read_bytes().strip().decode() not in msg  # key never printed
    out = admin.backup(settings)
    assert kf.parent != out.parent and out.parent not in kf.parents
    assert b"normal sugar" not in out.read_bytes()
    assert "already exists" in admin.genkey(settings)  # never replaced
    result = admin.restore(settings, out)
    assert result["sessions"] >= 1



# ---------- consent audit trail and release readiness ----------
def test_consent_events_record_no_content_and_follow_withdrawal_setting(app, client):
    from tests.conftest import browser
    store = app.state.services.store
    v = app.state.services.settings.notice_version
    fresh = browser(app, consent=False)
    fresh.get("/api/me")
    fresh.get("/api/me")  # notice shown twice -> recorded once per browser and version
    presented = [e for e in store.consent_events() if e["event"] == "notice_presented"]
    ids = [e["device_id"] for e in presented]
    assert len(ids) == len(set(ids)) >= 1 and all(e["notice_version"] == v for e in presented)
    sid = new_session(client)
    ask(client, sid)
    events = store.consent_events()
    assert {"device_id", "event", "notice_version", "at"} == set(events[0])
    assert any(e["event"] == "consent_given" for e in events)
    assert client.delete("/api/me").status_code == 200
    after = store.consent_events()
    withdrawn = [e for e in after if e["event"] == "consent_withdrawn"]
    # Default: matches the notice (full erasure) -> only an anonymous withdrawal event remains for that browser.
    assert withdrawn and withdrawn[-1]["device_id"] is None and withdrawn[-1]["notice_version"] == v
    raw = str(after)
    assert "my private symptom text" not in raw and "fever" not in raw


def test_consent_trail_can_be_kept_after_withdrawal_when_enabled(app, client):
    services = app.state.services
    services.settings.consent_audit_after_withdrawal = True
    try:
        client.delete("/api/me")
        kept = [e for e in services.store.consent_events() if e["device_id"]]
        assert any(e["event"] == "consent_withdrawn" for e in kept)
        assert any(e["event"] == "consent_given" for e in kept)
    finally:
        services.settings.consent_audit_after_withdrawal = False


def test_not_production_ready_without_privacy_contact(app, client):
    from app.readiness import blockers
    st = client.get("/api/status").json()
    assert st["production_ready"] is False and st["privacy_contact_set"] is False
    assert any("GRIEVANCE_CONTACT" in b for b in blockers(app.state.services.settings))
