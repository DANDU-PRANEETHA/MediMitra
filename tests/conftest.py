import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

HDR = {"X-MediMitra": "1"}


def make_settings(tmp_path, **kw) -> Settings:
    base = dict(sarvam_api_key="", gemini_api_key="", google_maps_api_key="", db_path=str(tmp_path / "t.db"),
                device_secret="s" * 40, backup_dir=str(tmp_path / "backups"),
                backup_key_file=str(tmp_path / "keys" / "backup_key"))
    base.update(kw)
    return Settings(_env_file=None, **base)


@pytest.fixture
def settings(tmp_path) -> Settings:
    return make_settings(tmp_path)


def browser(app, consent: bool = True, base_url: str = "http://testserver") -> TestClient:
    """A separate browser profile: its own cookie jar, so its own anonymous identity."""
    c = TestClient(app, headers=HDR, base_url=base_url)
    if consent:
        v = c.get("/api/me").json()["notice_version"]
        assert c.post("/api/consent", json={"version": v}).status_code == 200
    return c


@pytest.fixture
def app(settings):
    return create_app(settings)


@pytest.fixture
def client(app) -> TestClient:
    return browser(app)
