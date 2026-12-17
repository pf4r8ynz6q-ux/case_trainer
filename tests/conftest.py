"""Shared fixtures: the project root on the import path and a throw-away website."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


@pytest.fixture(name="app")
def app_fixture(tmp_path):
    """A website with its own empty database (cookies need no HTTPS in tests)."""
    from web import create_app  # pylint: disable=import-outside-toplevel
    return create_app({
        "TESTING": True, "DATABASE": str(tmp_path / "test.db"), "SECRET_KEY": "test-secret",
        "SESSION_COOKIE_SECURE": False, "INVITE_CODE": "", "REGISTRATION": "open",
    })
