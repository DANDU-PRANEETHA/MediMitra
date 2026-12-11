"""Fonts come from this server, so a visit sends nothing to Google and the page does not wait on a third party."""
import re

import pytest

from app.main import create_app

from .conftest import browser, make_settings

FILES = ["plus-jakarta-sans-latin.woff2", "plus-jakarta-sans-latin-ext.woff2", "noto-sans-telugu.woff2"]


@pytest.fixture
def client(tmp_path):
    return browser(create_app(make_settings(tmp_path)))


def test_the_page_and_styles_name_no_outside_font_host(client):
    page, css = client.get("/").text, client.get("/static/app.css").text
    for text in (page, css):
        assert "googleapis" not in text and "gstatic" not in text


def test_the_security_policy_no_longer_allows_font_hosts(client):
    csp = client.get("/").headers["content-security-policy"]
    assert "googleapis" not in csp and "gstatic" not in csp
    assert "font-src 'self'" in csp and "style-src 'self'" in csp


@pytest.mark.parametrize("name", FILES)
def test_each_font_file_is_served_and_is_woff2(client, name):
    r = client.get(f"/static/fonts/{name}")
    assert r.status_code == 200 and r.content[:4] == b"wOF2"


def test_every_font_file_is_declared_and_every_declaration_has_a_file(client):
    css = client.get("/static/app.css").text
    declared = set(re.findall(r"url\(/static/fonts/([^)]+)\)", css))
    assert declared == set(FILES)
