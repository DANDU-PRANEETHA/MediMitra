import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def make_settings(tmp_path, **kw) -> Settings:
    base = dict(sarvam_api_key="", gemini_api_key="", google_maps_api_key="", db_path=str(tmp_path / "t.db"))
    base.update(kw)
    return Settings(_env_file=None, **base)


@pytest.fixture
def settings(tmp_path) -> Settings:
    return make_settings(tmp_path)


@pytest.fixture
def client(settings) -> TestClient:
    return TestClient(create_app(settings))
