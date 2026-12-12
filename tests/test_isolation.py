"""Importing the app must not open a database: the test suite runs next to the live one."""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(code: str, tmp_path: Path) -> None:
    """Run `code` in a fresh interpreter whose working folder and database path are both inside tmp_path."""
    env = {**os.environ, "PYTHONPATH": str(ROOT), "DB_PATH": str(tmp_path / "data" / "x.db"),
           "DEVICE_SECRET": "s" * 40, "PYTHONDONTWRITEBYTECODE": "1"}
    subprocess.run([sys.executable, "-c", code], cwd=tmp_path, env=env, check=True)  # noqa: S603


def test_importing_the_app_module_creates_no_database(tmp_path):
    run("from app.main import create_app", tmp_path)
    assert not (tmp_path / "data").exists()


def test_server_entry_points_still_get_an_app(tmp_path):
    """uvicorn does getattr(app.main, 'app'); the Vercel entry does `from app.main import app`. One instance."""
    run("import app.main as m; from app.main import app; assert getattr(m, 'app') is app and app.title", tmp_path)
    assert (tmp_path / "data" / "x.db").exists()
