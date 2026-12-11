"""Second safety layer (docs/AUDIT_AND_PLAN.md step 2b). It can only ADD an emergency card, never remove one.
Fake Gemini, no network."""
import pytest

from app.agent import AgentReply, split_level
from app.safety import reply_demands_urgent_action

from .test_agent import agent, fake_client, text_resp
from .test_provider_failures import setup

HIST = [{"role": "user", "text": "I have a cough"}]


def turn(client, sid, text="I have a mild cough"):
    return client.post("/api/turn", data={"session_id": sid, "language": "en-IN", "text": text, "country": "IN"})


def model_says(services, text, level=None):
    async def reply(history, note, find_doctors):
        return AgentReply(text=text, level=level)
    services.agent.reply = reply


# ---- the level line ----
def test_level_line_is_read_and_removed():
    assert split_level("LEVEL: emergency\nGo now.") == ("emergency", "Go now.")
    assert split_level("level: Urgent \n\nSee a doctor today.") == ("urgent", "See a doctor today.")
    assert split_level("LEVEL: routine\nRest.") == ("routine", "Rest.")


def test_missing_or_odd_level_line_changes_nothing():
    assert split_level("Rest and drink water.") == (None, "Rest and drink water.")
    assert split_level("LEVEL: banana\nRest.") == (None, "LEVEL: banana\nRest.")


def test_agent_returns_the_level_and_the_person_never_hears_the_line():
    client, _ = fake_client([text_resp("LEVEL: emergency\nCall 112 now.")])
    ans = agent(client)
    r = __import__("asyncio").run(ans.reply(HIST, "note", None))
    assert r.level == "emergency" and r.text == "Call 112 now."


# ---- the model can raise the card ----
def test_model_level_emergency_adds_the_card_and_keeps_the_answer(tmp_path):
    services, client, sid = setup(tmp_path)
    model_says(services, "This sounds serious. Please get help.", level="emergency")
    r = turn(client, sid).json()
    assert r["emergency"] and "112" in str(r["emergency"]["numbers"]) and r["reply"].startswith("This sounds")
    assert r["audio_b64"]  # the model's own answer is still spoken


@pytest.mark.parametrize("level", ["urgent", "routine", None])
def test_other_levels_never_raise_the_card(tmp_path, level):
    services, client, sid = setup(tmp_path)
    model_says(services, "Rest and drink water.", level=level)
    assert turn(client, sid).json()["emergency"] is None


# ---- the answer itself can raise the card ----
@pytest.mark.parametrize("answer", [
    "Please go to the nearest hospital emergency right now.",
    "Call 112 immediately and stay with him.",
    "వెంటనే ఆసుపత్రికి వెళ్ళండి.",
    "तुरंत अस्पताल जाइए।",
])
def test_answer_that_orders_immediate_action_adds_the_card(answer):
    assert reply_demands_urgent_action(answer)


@pytest.mark.parametrize("answer", [
    "Rest and drink water. If you have trouble breathing, go to the emergency room right away.",
    "You may need to see a doctor in a day or two.",
    "Warning signs such as chest pain mean you should call 112 now.",
    "Should you feel faint, call 112 immediately.",
    "ఒకవేళ ఊపిరి ఆడకపోతే వెంటనే ఆసుపత్రికి వెళ్ళండి.",
    "अगर सांस फूले तो तुरंत अस्पताल जाइए।",
    "Hospitals are open now. Rest well.",
    "ఆసుపత్రికి వెంటనే వెళ్ళకండి, విశ్రాంతి తీసుకోండి.",
])
def test_conditional_or_ordinary_answers_do_not_raise_it(answer):
    assert not reply_demands_urgent_action(answer)


def test_answer_guard_works_in_a_turn(tmp_path):
    services, client, sid = setup(tmp_path)
    model_says(services, "Please go to the hospital emergency right now.")
    assert turn(client, sid).json()["emergency"]


# ---- the card stays for the next few messages ----
def test_card_stays_for_a_few_messages_then_goes(tmp_path):
    services, client, sid = setup(tmp_path)
    model_says(services, "Rest and drink water.")
    first = turn(client, sid, "I have severe chest pain").json()
    assert first["emergency"] and not first["emergency"].get("reminder")
    later = [turn(client, sid, f"also my knee hurts {i}").json()["emergency"] for i in range(5)]
    assert later[0] and later[0]["reminder"] and later[1] and later[2]
    assert later[4] is None


def test_an_ordinary_session_never_gets_a_card(tmp_path):
    services, client, sid = setup(tmp_path)
    model_says(services, "Rest and drink water.")
    assert all(turn(client, sid, f"mild cough {i}").json()["emergency"] is None for i in range(4))


# ---- the off switch ----
def test_switch_turns_off_the_model_and_answer_layers_only(tmp_path):
    from app.main import create_app

    from .conftest import browser, make_settings
    app = create_app(make_settings(tmp_path, sarvam_api_key="fake-key", gemini_api_key="fake-key",
                                   safety_second_layer=False))
    client = browser(app)

    async def speak(text, lang=None):
        return b"mp3"
    app.state.services.voice.speak = speak
    model_says(app.state.services, "Go to the hospital emergency right now.", level="emergency")
    sid = client.post("/api/session", json={"language": "en-IN"}).json()["session_id"]
    assert turn(client, sid).json()["emergency"] is None
    assert turn(client, sid, "I have severe chest pain").json()["emergency"]  # the phrase list is always on


def test_a_reminder_after_a_crisis_keeps_the_gentle_crisis_card(tmp_path):
    services, client, sid = setup(tmp_path)
    model_says(services, "I am here with you.")
    first = turn(client, sid, "I want to end my life").json()
    later = turn(client, sid, "I do not know what to say").json()["emergency"]
    assert first["emergency"]["crisis"] and later and later["reminder"] and later["crisis"]
    assert later["numbers"] == first["emergency"]["numbers"]


def test_an_unexpected_error_response_carries_the_security_headers(tmp_path):
    from fastapi.testclient import TestClient

    from .conftest import HDR
    services, client, sid = setup(tmp_path)
    services.agent.reply = __import__("tests.test_provider_failures", fromlist=["failing"]).failing(RuntimeError("x"))
    quiet = TestClient(client.app, headers=HDR, raise_server_exceptions=False)
    quiet.cookies.update(client.cookies)
    form = {"session_id": sid, "language": "en-IN", "text": "I have a cough", "country": "IN"}
    r = quiet.post("/api/turn", data=form)
    assert r.status_code == 500 and r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["cache-control"] == "no-store"


def test_a_level_line_with_no_answer_still_gives_a_safe_emergency_line():
    import asyncio

    from .test_agent import HIST, agent, fake_client, text_resp
    client, _ = fake_client([text_resp("LEVEL: emergency")])
    ans = asyncio.run(agent(client).reply(HIST, "", None))
    assert ans.level == "emergency" and "emergency" in ans.text.lower()
