"""The welcome message (web/welcome.py): once per new user, by e-mail or as a page."""
import re
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest  # pylint: disable=import-error

from test_mail import confirm, login, logout, post, register, repo_of
from web import create_app, welcome
from web.db import connect

ICONS = {"quiz", "daily", "stats", "ref", "guide", "bell", "account", "phone"}


@pytest.fixture(name="client")
def client_fixture(app):
    """A browser with an empty cookie jar."""
    return app.test_client()


@pytest.fixture(name="outbox")
def outbox_fixture(app):
    """The list of e-mails the site has sent."""
    return app.extensions["mailer"].outbox


def is_welcomed(client):
    """True when the quiz menu opens instead of the welcome page."""
    return client.get("/quizzes").status_code == 200


def signed_up(app, hours):
    """Pretend that alice created her account some hours ago."""
    conn = connect(app.config["DATABASE"])
    created = datetime.now(timezone.utc) - timedelta(hours=hours)
    conn.execute("UPDATE users SET created = ? WHERE username = 'alice'", (created.isoformat(),))
    conn.commit()


# ---------- the page ----------
def test_without_an_address_the_page_comes_first_and_only_once(client, outbox):
    """The menu leads to it until it was opened; no e-mail."""
    register(client, email="")
    assert client.get("/quizzes").headers["Location"].endswith("/welcome")
    html = client.get("/welcome").get_data(as_text=True)
    assert "<h1>Welcome, alice</h1>" in html and "Start with a quiz" in html
    assert "Add an e-mail address there" in html and "<strong>Hint</strong>" in html
    assert is_welcomed(client) and not outbox
    again = client.get("/welcome").get_data(as_text=True)
    assert "<h1>How the app works</h1>" in again and "Welcome, alice" not in again
    assert 'href="/welcome"' in client.get("/account/").get_data(as_text=True)


def test_a_site_without_e_mail_shows_the_page_to_everyone(app, client):
    """An address does not help when nothing can be sent."""
    app.extensions["mailer"].mode = "off"
    register(client)
    assert not is_welcomed(client)
    html = client.get("/welcome").get_data(as_text=True)
    assert "Welcome, alice" in html and "Add an e-mail address" not in html
    assert is_welcomed(client)


def test_the_page_needs_a_login(client):
    """It shows a name and changes the account."""
    assert "/login" in client.get("/welcome").headers["Location"]


# ---------- the e-mail ----------
def test_with_an_address_it_is_mailed_after_the_confirmation(app, client, outbox):
    """The menu opens at once, the message comes with the confirmation, and there is no page."""
    register(client)
    html = client.get("/quizzes").get_data(as_text=True)
    assert "Open the link in it to confirm your address" in html and len(outbox) == 1
    assert "short introduction" in confirm(app, client).get_data(as_text=True)
    message = outbox[-1]
    assert len(outbox) == 2 and message["to"] == "alice@example.org"
    assert message["subject"] == "Case Trainer: how the app works"
    body = message["body"]
    assert body.startswith("Hello alice,") and "**" not in body and "{site}" not in body
    assert '"Hint" gives you' in body and body.count("org/quizzes") == 1
    for path in ("quizzes", "stats", "reference", "guide", "notifications/", "account/"):
        assert f"https://trainer.example.org/{path}\n" in body
    assert is_welcomed(client)
    assert "How the app works" in client.get("/welcome").get_data(as_text=True)


def test_a_second_address_brings_no_second_message(app, client, outbox):
    """Confirming a new address later is not a new sign-up."""
    register(client)
    confirm(app, client)
    post(client, "/account/email", {"email": "new@example.org", "current": "correct horse battery"},
         page="/account/email")
    assert "/verify/" in outbox[-1]["body"]
    assert "short introduction" not in confirm(app, client).get_data(as_text=True)
    assert sum("how the app works" in message["subject"] for message in outbox) == 1


def test_who_does_not_confirm_sees_the_page_after_a_day(app, client, outbox):
    """The link has run out, so the e-mail would never come."""
    register(client)
    signed_up(app, 23)
    assert is_welcomed(client)
    assert "How the app works" in client.get("/welcome").get_data(as_text=True)
    signed_up(app, 25)
    assert not is_welcomed(client)
    assert "Welcome, alice" in client.get("/welcome").get_data(as_text=True)
    assert is_welcomed(client)
    confirm(app, client)
    assert len(outbox) == 1  # one message for everybody, not two


def test_who_takes_the_address_away_sees_the_page(client):
    """Without an address there is nothing left to wait for."""
    register(client)
    post(client, "/account/email", {"email": "", "current": "correct horse battery"},
         page="/account/email")
    assert not is_welcomed(client)


# ---------- older accounts, the text ----------
def test_accounts_from_before_get_nothing(tmp_path):
    """The column is added with 1: these users know the app."""
    path = str(tmp_path / "old.db")
    settings = {"TESTING": True, "SECRET_KEY": "x" * 32, "DATABASE": path}
    create_app(settings)
    conn = sqlite3.connect(path)
    conn.execute("ALTER TABLE users DROP COLUMN welcomed")
    conn.execute("INSERT INTO users (username, pw_hash, created) VALUES ('old', 'x', '2025')")
    conn.commit()
    conn.close()
    app = create_app(settings)
    user = repo_of(app).users.by_name("old")
    assert user["welcomed"] == 1 and not welcome.due(user)


def test_the_text_file_is_complete(app, client):
    """Every card has a title, a text and a known icon, and leads to a page that opens."""
    text = app.extensions["welcome"]
    assert text["intro"].startswith("Case Trainer helps you")
    for card in text["cards"]:
        assert card["title"] and card["text"] and card["icon"] in ICONS
        assert set(card) <= {"title", "text", "icon", "page", "no_mail"}
    register(client, email="")
    html = client.get("/welcome").get_data(as_text=True)
    links = re.findall(r'<h2><a href="([^"]+)">', html)
    assert len(links) == sum("page" in card for card in text["cards"]) >= 6
    for link in links:
        assert client.get(link, follow_redirects=True).status_code == 200


def test_the_page_follows_the_account_not_the_browser(client):
    """Seen on one device is seen on all of them."""
    register(client, email="")
    logout(client)
    login(client, agent="Other/1")
    assert not is_welcomed(client)
    client.get("/welcome")
    logout(client)
    login(client)
    assert is_welcomed(client)
