"""New passwords: long enough, hard to guess, not leaked; the suggestion of a passkey."""
import hashlib
import re

import pytest  # pylint: disable=import-error

from web import passwords
from test_web import PASSWORD, db_of, post, register, repo_of  # pylint: disable=wrong-import-order

USER = {"username": "marie", "email": "marie.klein@example.org", "role": "user"}


@pytest.mark.parametrize("password", [
    "Wolke-Teller-Garten-47", "correct horse battery", "drei blaue Schuhe", "mZ8#kq2Lw9xT",
    "Passwort von Tante Erna", "marie mag keinen Kaffee"])
def test_good_passwords(password):
    """A few words, or a random mix from a password manager."""
    assert passwords.problem(USER, password) is None


@pytest.mark.parametrize("password, says", [
    ("Wolke-Tell", "at least 12"), ("x" * 129, "at most 128"), ("aaaaaaaaaaaaaa", "repeats"),
    ("Hallo!Hallo!Hallo!", "repeats"), ("123456789012", "Rows"), ("qwertzuiop123", "Rows"),
    ("abcdefgh4321", "Rows"), ("password12345", "common"), ("P4ssw0rt2026!", "common"),
    ("deutsch-german-26", "common"), ("Marie-2026-12", "Your name"),
    ("marie.klein@example.org", "Your name")])
def test_weak_passwords(password, says):
    """Every reason has its own message."""
    assert says in passwords.problem(USER, password)


def test_admins_need_more():
    """15 characters for admins and super users."""
    for role, fine in (("user", True), ("admin", False), ("super", False)):
        said = passwords.problem({**USER, "role": role}, "Wolke-Teller")
        assert (said is None) == fine
    assert "15 characters for an admin account" in said


def test_the_leak_check_sends_five_characters(monkeypatch):
    """Only the start of the hash goes out; entries with the count 0 are padding."""
    digest = hashlib.sha1(PASSWORD.encode()).hexdigest().upper()
    asked = []

    def answer(count):
        """A list that has the password with this count."""
        def lines(start):
            """The stand-in for the service."""
            asked.append(start)
            return ["0" * 35 + ":7", f"{digest[5:]}:{count}"]
        return lines

    monkeypatch.setattr(passwords, "_leaked_hashes", answer(12))
    assert passwords.leaked(PASSWORD) and "leaked" in passwords.problem(USER, PASSWORD)
    monkeypatch.setattr(passwords, "_leaked_hashes", answer(0))
    assert not passwords.leaked(PASSWORD) and passwords.problem(USER, PASSWORD) is None
    assert set(asked) == {digest[:5]}


def test_no_answer_from_the_list_stops_nobody(monkeypatch):
    """The service is down: the password counts as fine."""
    def down(_start):
        """No connection."""
        raise TimeoutError
    monkeypatch.setattr(passwords, "_leaked_hashes", down)
    assert passwords.problem(USER, PASSWORD) is None


def test_a_leaked_password_is_refused_on_the_site(app, client, monkeypatch):
    """At sign-up; the same password works once it is off the list."""
    monkeypatch.setattr(passwords, "leaked", lambda _password: True)
    html = register(client).get_data(as_text=True)
    assert "list of leaked passwords" in html and PASSWORD not in html
    assert 'value="alice"' in html  # what was typed stays, except for the passwords
    assert repo_of(app).users.by_name("alice") is None
    monkeypatch.setattr(passwords, "leaked", lambda _password: False)
    assert register(client).status_code == 302


def test_changing_a_password(app, client):
    """The same rules in the settings, with the length for the user's role."""
    register(client)
    page = "/account/password"

    def change(new):
        """Send the form and return the page that follows."""
        return post(client, page, {"current": PASSWORD, "new": new, "confirm": new}, page=page,
                    follow_redirects=True).get_data(as_text=True)

    assert 'minlength="12"' in client.get(page).get_data(as_text=True)
    assert "Very common words" in change("password12345")
    conn = db_of(app)
    conn.execute("UPDATE users SET role = 'admin'")
    conn.commit()
    assert 'minlength="15"' in client.get(page).get_data(as_text=True)
    assert "15 characters for an admin account" in change("Wolke-Teller")
    assert "Password changed" in change("Wolke-Teller-Garten")


def test_words_for_suggestions(client):
    """Enough different words, all easy to type on any keyboard; the page has them."""
    words = passwords.words()
    assert len(words) == len(set(words)) >= 512
    assert all(re.fullmatch("[A-Z][a-z]{2,10}", word) for word in words)
    html = client.get("/register").get_data(as_text=True)
    assert " ".join(words) in html and "password.js" in html


def test_a_passkey_is_suggested_once(client):
    """On the quiz menu after signing up, hidden until passkey.js finds a device that can do it."""
    register(client)
    html = client.get("/quizzes").get_data(as_text=True)
    assert re.search(r"<section[^>]*data-passkey-offer[^>]* hidden>", html)
    assert "passkey.js" in html
    assert "data-passkey-offer" not in client.get("/quizzes").get_data(as_text=True)
