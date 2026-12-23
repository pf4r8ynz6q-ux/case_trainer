"""Shared fixtures: the project root on the import path and a throw-away website.

``CT_TEST_BACKEND=d1`` runs every test through the Cloudflare D1 code path (against the local
stand-in server in ``fake_d1.py``) instead of SQLite.
"""
import os
import sys
from pathlib import Path

import pytest  # pylint: disable=import-error

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))


def make_app(tmp_path, backend):
    """A website with its own empty database (cookies need no HTTPS in tests)."""
    from web import create_app  # pylint: disable=import-outside-toplevel
    from web.mailer import Mailer  # pylint: disable=import-outside-toplevel
    settings = {"TESTING": True, "DATABASE": str(tmp_path / "test.db"), "SECRET_KEY": "test-secret",
                "SESSION_COOKIE_SECURE": False, "INVITE_CODE": "", "REGISTRATION": "open",
                "MAILER": Mailer("memory", sender="noreply@example.org"),
                "BASE_URL": "https://trainer.example.org", "D1": None}
    fake = None
    if backend == "d1":
        from fake_d1 import FakeD1  # pylint: disable=import-outside-toplevel
        fake = FakeD1(settings["DATABASE"])
        settings["D1"] = fake.settings
    app = create_app(settings)
    app.fake_d1 = fake
    return app


@pytest.fixture(autouse=True)
def no_leak_list(monkeypatch):
    """The tests never ask the real list of leaked passwords (web/passwords.py): it is empty."""
    from web import passwords  # pylint: disable=import-outside-toplevel
    monkeypatch.setattr(passwords, "_leaked_hashes", lambda _start: [])


@pytest.fixture(name="app")
def app_fixture(tmp_path):
    """The website on SQLite (or on D1 when CT_TEST_BACKEND=d1)."""
    app = make_app(tmp_path, os.environ.get("CT_TEST_BACKEND", "sqlite"))
    yield app
    if app.fake_d1:
        app.fake_d1.stop()


@pytest.fixture(name="client")
def client_fixture(app):
    """A browser with an empty cookie jar."""
    return app.test_client()


@pytest.fixture(name="d1_app")
def d1_app_fixture(tmp_path):
    """The website on the D1 code path, whatever CT_TEST_BACKEND says."""
    app = make_app(tmp_path, "d1")
    yield app
    app.fake_d1.stop()
