import asyncio
from types import SimpleNamespace

from google.genai import types

from app.agent import AgentError, HealthAgent, _brief
from app.config import Settings


class FakeModels:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    async def generate_content(self, model, contents, config):
        self.calls.append((model, list(contents)))
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def fake_client(responses):
    models = FakeModels(responses)
    return SimpleNamespace(aio=SimpleNamespace(models=models)), models


def text_resp(text):
    return SimpleNamespace(function_calls=None, text=text, candidates=[])


def call_resp(name, args):
    call = types.FunctionCall(name=name, args=args)
    content = types.Content(role="model", parts=[types.Part(function_call=call)])
    return SimpleNamespace(function_calls=[call], text=None, candidates=[SimpleNamespace(content=content)])


def agent(client):
    return HealthAgent(Settings(_env_file=None, gemini_api_key="g-test"), client=client)


HIST = [{"role": "user", "text": "skin rash, need a doctor in Guntur"}]


def test_tool_loop_calls_find_doctors_and_returns_final_text():
    client, models = fake_client([call_resp("find_doctors", {"specialty": "dermatologist", "place": "Guntur"}),
                                  text_resp("Here are nearby skin doctors.")])
    got = []

    async def find(args):
        got.append(args)
        return {"query": "dermatologist", "places": [{"name": "X", "distance_km": 1.2, "rating": 4.5,
                                                      "reviews": 10}], "radius_km": 25, "source": "Google Maps"}

    ans = asyncio.run(agent(client).reply(HIST, "Reply in English.", find))
    assert ans.text == "Here are nearby skin doctors."
    assert got == [{"specialty": "dermatologist", "place": "Guntur"}]
    assert len(ans.tool_results) == 1 and len(models.calls) == 2


def test_falls_back_to_second_model_on_overload():
    client, models = fake_client([RuntimeError("503 UNAVAILABLE"), text_resp("ok")])
    ans = asyncio.run(agent(client).reply(HIST, "", None))
    assert ans.text == "ok"
    assert models.calls[0][0] != models.calls[1][0]


def test_quota_on_main_model_falls_back():
    client, models = fake_client([RuntimeError("429 RESOURCE_EXHAUSTED quota"), text_resp("from backup")])
    assert asyncio.run(agent(client).reply(HIST, "", None)).text == "from backup"


def test_quota_error_maps_to_429():
    client, _ = fake_client([RuntimeError("429 RESOURCE_EXHAUSTED quota"), RuntimeError("429 RESOURCE_EXHAUSTED")])
    try:
        asyncio.run(agent(client).reply(HIST, "", None))
    except AgentError as e:
        assert e.status == 429
    else:
        raise AssertionError("expected AgentError")


def test_missing_key_is_503():
    a = HealthAgent(Settings(_env_file=None, gemini_api_key=""))
    try:
        asyncio.run(a.reply(HIST, "", None))
    except AgentError as e:
        assert e.status == 503
    else:
        raise AssertionError("expected AgentError")


def test_brief_flags_ratings_only_when_present():
    no = _brief({"places": [{"name": "A", "distance_km": 1}], "query": "q"})
    yes = _brief({"places": [{"name": "A", "distance_km": 1, "rating": 4.2}], "query": "q"})
    assert no["has_ratings"] is False and yes["has_ratings"] is True


def test_exhausted_model_is_skipped_for_a_while():
    client, models = fake_client([RuntimeError("429 RESOURCE_EXHAUSTED"), text_resp("a"), text_resp("b")])
    a = agent(client)
    asyncio.run(a.reply(HIST, "", None))
    asyncio.run(a.reply(HIST, "", None))
    used = [m for m, _ in models.calls]
    assert used[0] != used[1] and used[1] == used[2]  # second turn goes straight to the backup model


def test_client_timeout_on_primary_falls_back_to_backup_model():
    import httpx
    client, models = fake_client([httpx.ReadTimeout(""), text_resp("Rest and drink fluids.")])
    out = asyncio.run(agent(client).reply([{"role": "user", "text": "headache"}], "", None))
    assert out.text == "Rest and drink fluids."
    assert [m for m, _ in models.calls] == ["gemini-3.5-flash", "gemini-3.1-flash-lite"]


def test_both_models_timing_out_gives_a_clear_message():
    import httpx

    import pytest
    client, _ = fake_client([httpx.ReadTimeout(""), httpx.ReadTimeout("")])
    with pytest.raises(AgentError) as e:
        asyncio.run(agent(client).reply([{"role": "user", "text": "headache"}], "", None))
    assert e.value.status == 504 and "too long" in str(e.value)


def test_whole_answer_has_a_deadline():
    import pytest

    class Slow:
        async def generate_content(self, model, contents, config):
            await asyncio.sleep(5)
    client = SimpleNamespace(aio=SimpleNamespace(models=Slow()))
    a = HealthAgent(Settings(_env_file=None, gemini_api_key="g-test", gemini_turn_deadline_s=0.2), client=client)
    with pytest.raises(AgentError) as e:
        asyncio.run(a.reply([{"role": "user", "text": "headache"}], "", None))
    assert e.value.status == 504


def test_quota_exhaustion_on_both_models_is_a_friendly_429():
    import pytest
    client, _ = fake_client([RuntimeError("429 RESOURCE_EXHAUSTED quota"), RuntimeError("429 RESOURCE_EXHAUSTED")])
    with pytest.raises(AgentError) as e:
        asyncio.run(agent(client).reply([{"role": "user", "text": "headache"}], "", None))
    assert e.value.status == 429 and "try again" in str(e.value)
