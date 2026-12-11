"""Quick emergency check (docs/AUDIT_AND_PLAN.md step 2d): four yes/no questions that need no microphone, no model and
no network call beyond the page's own files. The numbers always come from the person's region, never from this file."""
import json
import re
from pathlib import Path

import pytest

from app.main import create_app

from .conftest import browser, make_settings

STATIC = Path(__file__).resolve().parent.parent / "app" / "static"
LANGS = ("en", "te", "hi")


@pytest.fixture
def client(tmp_path):
    return browser(create_app(make_settings(tmp_path)))


@pytest.fixture
def data():
    return json.loads((STATIC / "quickcheck.json").read_text(encoding="utf-8"))


def texts(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for v in node.values():
            yield from texts(v)
    elif isinstance(node, list):
        for v in node:
            yield from texts(v)


def test_four_questions_in_the_government_order(data):
    assert [q["id"] for q in data["questions"]] == ["not_responding", "breathing", "bleeding", "fit"]


def test_every_question_and_first_aid_line_exists_in_all_three_languages(data):
    for q in data["questions"]:
        for field in ("ask", "first_aid"):
            assert set(q[field]) == set(LANGS), (q["id"], field)
            assert all(len(q[field][lang].strip()) > 10 for lang in LANGS), (q["id"], field)
    for key in ("title", "yes", "no", "call_now", "none_of_these", "back", "source_note"):
        assert set(data[key]) == set(LANGS) and all(data[key][lang].strip() for lang in LANGS), key


def test_no_phone_number_is_written_in_the_file(data):
    # Numbers come from the region. {num} is the placeholder; a literal 112, 108, 999 or 911 would be a second source.
    for t in texts(data):
        assert not re.search(r"\d{3}", t), t


def test_first_aid_never_mentions_medicine_or_a_dose(data):
    bad = re.compile(r"\b(?:mg|ml|tablets?|pills?|medicine|dose|injection|drops)\b|టాబ్లెట్|మాత్ర|दवा|गोली", re.I)
    for q in data["questions"]:
        for lang in LANGS:
            assert not bad.search(q["first_aid"][lang]), (q["id"], lang)


def test_the_file_and_the_script_are_served_by_the_app(client):
    r = client.get("/static/quickcheck.json")
    assert r.status_code == 200 and r.json()["questions"]
    js, page = client.get("/static/app.js").text, client.get("/").text
    assert "quickcheck.json" in js and 'id="btn-quick"' in page and 'id="quick"' in page


def test_the_panel_is_a_closed_dialog_until_asked_for(client):
    page = client.get("/").text
    assert re.search(r'<dialog[^>]*id="quick"', page) and not re.search(r'<dialog[^>]*id="quick"[^>]*\bopen\b', page)
