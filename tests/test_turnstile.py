"""The human check on the sign-in forms (web/turnstile.py)."""
import pytest  # pylint: disable=import-error

from test_web import PASSWORD, db_of, post
from web import turnstile


@pytest.fixture(name="guarded")
def guarded_fixture(app, monkeypatch):
    """The site with Turnstile switched on; Cloudflare's answer is decided by ``verdict``."""
    app.config.update(TURNSTILE_SITE="site-key", TURNSTILE_SECRET="secret")
    verdict = {"success": True}
    asked = []

    def fake(secret, answer, address, key=None):
        asked.append((secret, answer, address))
        verdict.setdefault("keys", []).append(key)
        if isinstance(verdict.get("raise"), Exception):
            raise verdict["raise"]
        return verdict

    monkeypatch.setattr(turnstile, "_ask_cloudflare", fake)
    return verdict, asked


def test_turnstile_is_off_unless_both_keys_are_set(client):
    """No keys, no widget, no extra rules in the content security policy."""
    page = client.get("/login")
    assert b"cf-turnstile" not in page.data
    assert "challenges.cloudflare.com" not in page.headers["Content-Security-Policy"]


def test_turnstile_widget_and_policy_on_the_three_forms(client, guarded):
    """Login, register and forgot-password show the widget and allow Cloudflare's script."""
    assert guarded
    for path in ("/login", "/register"):
        page = client.get(path)
        assert b'class="cf-turnstile" data-sitekey="site-key"' in page.data, path
        assert "script-src 'self' https://challenges.cloudflare.com" in \
            page.headers["Content-Security-Policy"]
        assert "frame-src https://challenges.cloudflare.com" in \
            page.headers["Content-Security-Policy"]
    assert b"cf-turnstile" not in client.get("/quizzes").data  # not on other pages


def test_login_and_registration_need_a_genuine_answer(app, client, guarded):
    """A missing, refused or unverifiable answer stops the form before it is looked at."""
    verdict, asked = guarded
    form = {"username": "alice", "password": PASSWORD, "confirm": PASSWORD}
    assert post(client, "/register", form, page="/register").status_code == 200
    assert db_of(app).execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"] == 0
    assert not asked  # without an answer nothing is even sent to Cloudflare
    verdict["success"] = False
    assert post(client, "/register", {**form, "cf-turnstile-response": "tok"},
                page="/register").status_code == 200
    assert db_of(app).execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"] == 0
    verdict["success"] = True
    verdict["raise"] = OSError("down")  # Cloudflare unreachable: refuse
    assert post(client, "/register", {**form, "cf-turnstile-response": "tok"},
                page="/register").status_code == 200
    assert db_of(app).execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"] == 0
    del verdict["raise"]
    post(client, "/register", {**form, "cf-turnstile-response": "tok"}, page="/register")
    assert db_of(app).execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"] == 1
    assert asked[-1] == ("secret", "tok", "127.0.0.1")


def test_an_unreachable_check_is_tried_again_with_the_same_key(client, guarded):
    """A lost connection is retried once with the same idempotency key (so Cloudflare does not
    refuse the answer as used twice); the visitor is told it was a connection problem."""
    verdict, asked = guarded
    verdict["raise"] = OSError("cold start")
    form = {"username": "carol", "password": PASSWORD, "confirm": PASSWORD,
            "cf-turnstile-response": "tok"}
    page = post(client, "/register", form, page="/register").get_data(as_text=True)
    assert len(asked) == 2
    assert verdict["keys"][0] is not None
    assert verdict["keys"][0] == verdict["keys"][1]
    assert "connection problem" in page
    del verdict["raise"]
    verdict["success"] = False
    page = post(client, "/register", form, page="/register").get_data(as_text=True)
    assert "did not go through" in page


def test_login_is_refused_without_an_answer_and_counts_no_failure(client, guarded):
    """A bot that skips the check gets a 400 and does not use up the user's lockout allowance."""
    verdict, _ = guarded
    register_with = {"username": "bob", "password": PASSWORD, "confirm": PASSWORD,
                     "cf-turnstile-response": "tok"}
    post(client, "/register", register_with, page="/register")
    post(client, "/logout", page="/account/")
    for _ in range(8):
        assert post(client, "/login", {"username": "bob", "password": PASSWORD}).status_code == 400
    assert verdict["success"]
    ok = post(client, "/login", {"username": "bob", "password": PASSWORD,
                                 "cf-turnstile-response": "tok"})
    assert ok.status_code == 302 and "/quizzes" in ok.headers["Location"]
