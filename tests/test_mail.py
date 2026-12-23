"""E-mail features: confirmation, password reset, login alerts, two-factor login, migration."""
import re
import sqlite3
import time

import pytest  # pylint: disable=import-error

from web import create_app, totp
from web.db import connect, init_db, open_repo
from web.mailer import Mailer, from_environment, valid_address

PASSWORD = "correct horse battery"
NEW_PASSWORD = "another long passphrase"
EMAIL = "alice@example.org"


def token(client, path="/login"):
    """CSRF token of the form on a page."""
    html = client.get(path).get_data(as_text=True)
    return re.search(r'name="_csrf" value="([^"]+)"', html).group(1)


def post(client, path, data=None, page="/login", **kwargs):
    """POST a form with a valid CSRF token."""
    data = dict(data or {}, _csrf=token(client, page))
    return client.post(path, data=data, **kwargs)


def register(client, name="alice", email=EMAIL, password=PASSWORD):
    """Create an account through the form."""
    return post(client, "/register", {"username": name, "password": password,
                                      "confirm": password, "email": email}, page="/register")


def login(client, name="alice", password=PASSWORD, agent=None):
    """Log in through the form (``agent`` sets the browser name; default: the test client's)."""
    return post(client, "/login", {"username": name, "password": password},
                headers={"User-Agent": agent} if agent else None)


def logout(client):
    """Log out."""
    return post(client, "/logout", page="/account/")


def link_in(app, index=-1):
    """The path of the link in an e-mail sent by the site (the box is the memory mailer)."""
    body = app.extensions["mailer"].outbox[index]["body"]
    return re.search(r"https://trainer\.example\.org(/\S+)", body).group(1)


def confirm(app, client):
    """Open the confirmation link of the last e-mail."""
    return client.get(link_in(app))


def repo_of(app):
    """Data objects on a direct connection."""
    return open_repo(connect(app.config["DATABASE"]))


@pytest.fixture(name="outbox")
def outbox_fixture(app):
    """The list of e-mails the site has sent."""
    return app.extensions["mailer"].outbox


# ---------- small pieces ----------
def test_totp_matches_the_rfc_6238_vector():
    """RFC 6238 appendix B: secret '12345678901234567890' at t=59 gives 287082."""
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
    assert totp.code_at(secret, 59 // 30) == "287082"
    assert totp.check(secret, "287 082", 0, now=59) == 1
    assert totp.check(secret, "287082", 1, now=59) is None  # already used
    assert totp.check(secret, "000000", 0, now=59) is None
    assert totp.check(secret, "28708", 0, now=59) is None


def test_address_check_rejects_injection_and_junk():
    """Only plain single addresses pass."""
    assert valid_address("a.b+c@example.co.uk")
    for bad in ("", "no-at-sign", "a@b", "a b@example.org", "a@example.org\nBcc: x@y.org",
                "a@example.org,b@example.org", '"a"@example.org', "x" * 300 + "@example.org"):
        assert not valid_address(bad)


def test_mailer_environment_rules():
    """SMTP needs a host and a sender; without settings the mailer is off."""
    assert from_environment({}).mode == "off"
    assert from_environment({"CT_MAIL": "console"}).mode == "console"
    with pytest.raises(RuntimeError):
        from_environment({"CT_SMTP_HOST": "smtp.example.org"})
    mailer = from_environment({"CT_SMTP_HOST": "smtp.example.org", "CT_MAIL_FROM": "a@example.org",
                               "CT_SMTP_USER": "u", "CT_SMTP_PASSWORD": "p"})
    assert mailer.mode == "smtp" and mailer.smtp["port"] == "465"


def test_message_headers_cannot_be_injected():
    """A line break in an address or subject never becomes a header."""
    mailer = Mailer("memory", sender="noreply@example.org")
    mailer.send("a@example.org\nBcc: evil@example.org", "x", "y")
    assert not mailer.outbox
    with pytest.raises(ValueError):
        mailer.build("a@example.org", "Hi\nBcc: evil@example.org", "y")


def test_smtp_site_needs_an_https_base_url(tmp_path):
    """Links in e-mails must not depend on the Host header."""
    smtp = Mailer("smtp", {"host": "smtp.example.org"}, "a@example.org")
    with pytest.raises(RuntimeError):
        create_app({"DATABASE": str(tmp_path / "x.db"), "SECRET_KEY": "k", "MAILER": smtp,
                    "BASE_URL": "http://example.org"})


def test_old_databases_are_upgraded(tmp_path):
    """A database from before e-mail support gains the new columns and keeps its users."""
    path = str(tmp_path / "old.db")
    old = sqlite3.connect(path)
    old.executescript("""CREATE TABLE users (id INTEGER PRIMARY KEY, username TEXT NOT NULL
        UNIQUE COLLATE NOCASE, pw_hash TEXT NOT NULL, created TEXT NOT NULL,
        theme TEXT NOT NULL DEFAULT 'light', totp_secret TEXT);
        INSERT INTO users (username, pw_hash, created) VALUES ('old', 'x', '2026-01-01');""")
    old.commit()
    old.close()
    init_db(path)
    init_db(path)  # running it again changes nothing
    user = open_repo(connect(path)).users.by_name("old")
    assert user["email"] is None and user["login_alerts"] == 1 and user["recovery"] == "[]"


# ---------- confirmation ----------
def test_registration_sends_a_link_that_confirms_once(app, client, outbox):
    """The link confirms the address; using it again fails."""
    register(client)
    assert len(outbox) == 1 and outbox[0]["to"] == EMAIL
    path = link_in(app)
    assert "trainer.example.org" in outbox[0]["body"]
    assert client.get(path).status_code == 200
    assert repo_of(app).users.by_name("alice")["email_verified"] == 1
    assert client.get(path).status_code == 400


def test_registration_without_or_with_bad_email(client, outbox):
    """The address is optional, but a wrong or used one is refused."""
    assert register(client, "bob", email="").status_code == 302
    assert not outbox
    logout(client)
    assert b"does not look right" in register(client, "carl", email="nonsense").data
    assert register(client, "dora", email="Dora@Example.org").status_code == 302
    logout(client)
    assert b"already used" in register(client, "dora2", email="dora@example.org").data


def test_tokens_are_stored_only_as_hashes(app, client):
    """The database never holds a usable link."""
    register(client)
    secret = link_in(app).rsplit("/", 1)[1]
    rows = connect(app.config["DATABASE"]).execute("SELECT token_hash FROM tokens").fetchall()
    assert rows and all(secret not in row["token_hash"] for row in rows)


def test_changing_the_address_needs_the_password_and_reconfirms(app, client, outbox):
    """A new address is unconfirmed until its link is opened; the old one is told."""
    register(client)
    confirm(app, client)
    bad = post(client, "/account/email", {"email": "new@example.org", "current": "wrong"},
               page="/account/")
    assert bad.status_code == 302 and repo_of(app).users.by_name("alice")["email"] == EMAIL
    post(client, "/account/email", {"email": "new@example.org", "current": PASSWORD},
         page="/account/")
    user = repo_of(app).users.by_name("alice")
    assert user["email"] == "new@example.org" and user["email_verified"] == 0
    assert outbox[-2]["to"] == EMAIL and outbox[-1]["to"] == "new@example.org"
    assert client.get(link_in(app)).status_code == 200
    assert repo_of(app).users.by_name("alice")["email_verified"] == 1


def test_a_link_for_an_old_address_stops_working(app, client):
    """Changing the address cancels the earlier confirmation link."""
    register(client)
    old_link = link_in(app)
    post(client, "/account/email", {"email": "new@example.org", "current": PASSWORD},
         page="/account/")
    assert client.get(old_link).status_code == 400


# ---------- password reset ----------
def test_reset_flow(app, client, outbox):
    """Forgot, link, new password; the link works once and logs other devices out."""
    register(client)
    confirm(app, client)
    other = app.test_client()
    login(other)
    assert other.get("/quizzes").status_code == 200
    anonymous = app.test_client()
    reply = post(anonymous, "/forgot", {"email": EMAIL.upper()}, page="/forgot")
    assert reply.status_code == 302
    path = link_in(app)
    assert path.startswith("/reset/")
    assert anonymous.get(path).status_code == 200
    mismatch = post(anonymous, path, {"new": NEW_PASSWORD, "confirm": "x"}, page=path)
    assert b"differ" in mismatch.data
    short = post(anonymous, path, {"new": "short", "confirm": "short"}, page=path)
    assert b"at least 10" in short.data
    assert post(anonymous, path, {"new": NEW_PASSWORD, "confirm": NEW_PASSWORD},
                page=path).status_code == 302
    assert anonymous.get(path).status_code == 400
    assert post(anonymous, path, {"new": NEW_PASSWORD, "confirm": NEW_PASSWORD},
                page="/login").status_code == 400
    assert other.get("/quizzes").status_code == 302  # session version changed
    assert login(app.test_client(), password=PASSWORD).status_code == 200  # old one refused
    assert login(app.test_client(), password=NEW_PASSWORD).status_code == 302
    assert "password was changed" in outbox[-1]["subject"]


def test_reset_answers_the_same_for_every_address(client, outbox):
    """No difference between an unknown, an unconfirmed and a confirmed address."""
    register(client, "bob", email="bob@example.org")  # not confirmed
    logout(client)
    replies = []
    for address in ("nobody@example.org", "bob@example.org"):
        replies.append(post(client, "/forgot", {"email": address}, page="/forgot"))
    assert {(r.status_code, r.headers["Location"]) for r in replies} == {(302, "/login")}
    assert len(outbox) == 1  # only the confirmation mail from registering
    assert b"reset link" in client.get("/login").data


def test_reset_requests_are_limited(app, client, outbox):
    """More than three requests for one address in 15 minutes send nothing more."""
    register(client)
    confirm(app, client)
    sent = len(outbox)
    for _ in range(6):
        post(client, "/forgot", {"email": EMAIL}, page="/forgot")
    assert len(outbox) - sent == 3


def test_reset_link_dies_when_the_address_changes(app, client):
    """A link sent to an address that is no longer on the account does nothing."""
    register(client)
    confirm(app, client)
    post(client, "/forgot", {"email": EMAIL}, page="/forgot")
    path = link_in(app)
    post(client, "/account/email", {"email": "new@example.org", "current": PASSWORD},
         page="/account/")
    assert client.get(path).status_code == 400


def test_mail_features_are_hidden_when_mail_is_off(tmp_path):
    """Without a mailer the site behaves as before: no forgot page, no reset."""
    quiet = create_app({"TESTING": True, "DATABASE": str(tmp_path / "q.db"), "SECRET_KEY": "k",
                        "SESSION_COOKIE_SECURE": False, "MAILER": Mailer("off")})
    client = quiet.test_client()
    assert client.get("/forgot").status_code == 404
    assert client.get("/reset/abc").status_code == 400
    assert b"Forgot" not in client.get("/login").data


def test_links_use_the_configured_address_not_the_host_header(app):
    """A forged Host header cannot point e-mailed links at another site."""
    from web import mailing  # pylint: disable=import-outside-toplevel
    with app.test_request_context("/", headers={"Host": "evil.example"}):
        assert mailing.base_url() == "https://trainer.example.org"


# ---------- login alerts ----------
def test_alert_only_for_a_new_browser(app, client, outbox):
    """The first browser, and browsers seen before, send nothing; a new one does."""
    register(client)
    confirm(app, client)
    count = len(outbox)
    logout(client)
    login(client)
    assert len(outbox) == count  # the browser that registered
    logout(client)
    login(client, agent="Firefox/200")
    assert len(outbox) == count + 1 and "new login" in outbox[-1]["subject"]
    logout(client)
    login(client, agent="Firefox/200")
    assert len(outbox) == count + 1  # known now


def test_alert_needs_confirmed_address_and_can_be_switched_off(app, client, outbox):
    """No alert for an unconfirmed address, or when the user turned alerts off."""
    register(client)
    logout(client)
    login(client, agent="A/1")
    login(client, agent="B/1")
    assert len(outbox) == 1  # only the confirmation mail
    confirm(app, client)
    post(client, "/account/alerts", page="/account/")
    logout(client)
    login(client, agent="C/1")
    assert len(outbox) == 2  # and the welcome message, which came with the confirmation


# ---------- two-factor login ----------
def enable_2fa(client):
    """Set up two-factor login; returns (secret, recovery codes)."""
    post(client, "/account/2fa/start", page="/account/2fa")
    page = client.get("/account/2fa").get_data(as_text=True)
    secret = re.search(r"<code>([A-Z2-7 ]+)</code>", page).group(1).replace(" ", "")
    code = totp.code_at(secret, int(time.time() // 30))
    reply = post(client, "/account/2fa/enable", {"code": code}, page="/account/2fa")
    codes = re.findall(r"\b[0-9a-f]{5}-[0-9a-f]{5}\b", reply.get_data(as_text=True))
    return secret, codes


def next_code(secret):
    """A valid code for the next time step (later than the one used while setting up)."""
    return totp.code_at(secret, int(time.time() // 30) + 1)


def test_two_factor_setup_and_login(client):
    """With 2FA on the password alone does not log in; a code does, but only once."""
    register(client)
    secret, codes = enable_2fa(client)
    assert len(codes) == 8
    logout(client)
    reply = login(client)
    assert reply.headers["Location"].endswith("/login/2fa")
    assert client.get("/quizzes").status_code == 302  # not logged in yet
    wrong = post(client, "/login/2fa", {"code": "000000"}, page="/login/2fa")
    assert wrong.status_code == 200 and b"not right" in wrong.data
    code = next_code(secret)
    assert post(client, "/login/2fa", {"code": code}, page="/login/2fa").status_code == 302
    assert client.get("/quizzes").status_code == 200
    logout(client)
    login(client)
    replay = post(client, "/login/2fa", {"code": code}, page="/login/2fa")
    assert replay.status_code == 200 and client.get("/quizzes").status_code == 302


def test_recovery_code_works_once(app, client):
    """A recovery code replaces the app code a single time."""
    register(client)
    _secret, codes = enable_2fa(client)
    logout(client)
    login(client)
    first = post(client, "/login/2fa", {"code": codes[0].upper()}, page="/login/2fa")
    assert first.status_code == 302 and client.get("/quizzes").status_code == 200
    logout(client)
    login(client)
    again = post(client, "/login/2fa", {"code": codes[0]}, page="/login/2fa")
    assert again.status_code == 200 and client.get("/quizzes").status_code == 302
    recovery = repo_of(app).users.by_name("alice")["recovery"]
    assert recovery.count('"') == 2 * 7  # seven hashes left, none readable
    assert codes[1].replace("-", "") not in recovery


def test_wrong_codes_lock_the_second_step(client):
    """Five wrong codes block further tries for a while, even the right code."""
    register(client)
    secret, _codes = enable_2fa(client)
    logout(client)
    login(client)
    for _ in range(5):
        post(client, "/login/2fa", {"code": "000000"}, page="/login/2fa")
    locked = post(client, "/login/2fa", {"code": next_code(secret)}, page="/login/2fa")
    assert locked.status_code == 429


def test_second_step_times_out(client):
    """Waiting too long after the password starts the login over."""
    register(client)
    enable_2fa(client)
    logout(client)
    login(client)
    with client.session_transaction() as sess:
        sess["pending"] = dict(sess["pending"], ts=sess["pending"]["ts"] - 600)
    assert client.get("/login/2fa").status_code == 302


def test_second_step_is_unreachable_without_the_password(client):
    """Opening the code page directly just goes back to the login."""
    assert client.get("/login/2fa").headers["Location"].endswith("/login")


def test_the_set_up_page_links_to_the_authenticator_app(app, client):
    """The link holds the same key as the text above it."""
    register(client)
    post(client, "/account/2fa/start", page="/account/2fa")
    page = client.get("/account/2fa").get_data(as_text=True)
    target = re.search(r'<a href="([^"]+)">Open it directly in the app</a>', page).group(1)
    secret = repo_of(app).users.by_name("alice")["totp_secret"]
    assert target.startswith("otpauth://totp/Case%20Trainer%3Aalice?")
    assert f"?secret={secret}&amp;issuer=Case%20Trainer&amp;" in target
    assert totp.spaced(secret) in page


def test_switching_two_factor_off_needs_password_and_code(app, client):
    """Both the password and a current code are required."""
    register(client)
    secret, _codes = enable_2fa(client)
    post(client, "/account/2fa/disable", {"current": "wrong", "code": next_code(secret)},
         page="/account/2fa")
    assert repo_of(app).users.by_name("alice")["totp_enabled"] == 1
    post(client, "/account/2fa/disable", {"current": PASSWORD, "code": next_code(secret)},
         page="/account/2fa")
    assert repo_of(app).users.by_name("alice")["totp_enabled"] == 0


def test_unconfirmed_setup_does_not_lock_anyone_out(client):
    """Starting the setup without confirming a code leaves the login as it was."""
    register(client)
    post(client, "/account/2fa/start", page="/account/2fa")
    assert post(client, "/account/2fa/enable", {"code": "123456"}, page="/account/2fa") \
        .status_code == 302
    logout(client)
    assert login(client).headers["Location"].endswith("/quizzes")


# ---------- admin tool ----------
def test_admin_set_email_and_disable_2fa(app, client, monkeypatch, capsys):
    """The admin commands add a confirmed address and clear lost two-factor setups."""
    from web import admin  # pylint: disable=import-outside-toplevel
    register(client, email="")
    enable_2fa(client)
    monkeypatch.setenv("CT_DB", app.config["DATABASE"])
    admin.main(["set-email", "alice", "admin-set@example.org"])
    user = repo_of(app).users.by_name("alice")
    assert user["email"] == "admin-set@example.org" and user["email_verified"] == 1
    admin.main(["disable-2fa", "alice"])
    assert repo_of(app).users.by_name("alice")["totp_enabled"] == 0
    admin.main(["list-users"])
    assert "admin-set@example.org (confirmed)" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        admin.main(["set-email", "alice", "bad address"])
    with pytest.raises(SystemExit):
        admin.main(["set-email", "ghost", "x@example.org"])


@pytest.mark.usefixtures("outbox")
def test_reset_leaves_a_trace_without_secrets(client, caplog):
    """The log says why no mail went out, and never holds a link or an address."""
    caplog.set_level("INFO", logger="case_trainer.mail")
    post(client, "/forgot", {"email": "nobody@example.org"}, page="/forgot")
    assert "no account with that address" in caplog.text
    assert "nobody@example.org" not in caplog.text and "/reset/" not in caplog.text


# ---------- a code by e-mail when Face ID is on ----------
def add_device(app, name="alice"):
    """Switch Face ID on for an account (one stored device)."""
    user = repo_of(app).users.by_name(name)
    repo_of(app).passkeys.add(user["id"], {"cred_id": f"cred-{name}", "public_key": "k",
                                           "sign_count": 0, "name": "Added today",
                                           "created": "2026-12-21"})


def code_in(outbox):
    """The six digits of the last e-mail."""
    return re.search(r"login code is (\d{6})\n", outbox[-1]["body"]).group(1)


def enter(client, code):
    """Type a code on the second page of the login."""
    return post(client, "/login/2fa", {"code": code}, page="/login/2fa")


def not_code(code):
    """Six digits that are certainly not this code."""
    return f"{(int(code) + 1) % 10 ** 6:06d}"


@pytest.fixture(name="face_id")
def face_id_fixture(app, client):
    """The site with alice: confirmed address, Face ID on, nobody logged in."""
    register(client)
    confirm(app, client)
    add_device(app)
    return app


def test_password_with_face_id_on_needs_the_mailed_code(face_id, outbox):
    """The password alone gives no session; the code does, once, and only the right one."""
    browser = face_id.test_client()
    assert login(browser).headers["Location"].endswith("/login/2fa")
    assert browser.get("/quizzes").status_code == 302
    page = browser.get("/login/2fa").get_data(as_text=True)
    assert "a…@example.org" in page and EMAIL not in page
    code = code_in(outbox)
    assert code not in outbox[-1]["subject"]  # subjects are logged
    enter(browser, not_code(code))
    assert browser.get("/quizzes").status_code == 302
    assert enter(browser, code).status_code == 302
    assert browser.get("/quizzes").status_code == 200
    again = face_id.test_client()
    login(again)
    enter(again, code)  # used up
    assert again.get("/quizzes").status_code == 302


def test_mailed_code_does_not_open_the_admin_pages(face_id, outbox):
    """Whoever reads the mailbox could reset the password too, so it is not the extra sign-in."""
    conn = connect(face_id.config["DATABASE"])
    conn.execute("UPDATE users SET role = 'super'")
    conn.commit()
    browser = face_id.test_client()
    login(browser)
    enter(browser, code_in(outbox))
    assert browser.get("/quizzes").status_code == 200
    assert browser.get("/admin/").status_code == 403


def test_nobody_is_locked_out_without_a_confirmed_address(app, client, outbox):
    """No confirmed address: the password is enough, and the Security tab says so."""
    register(client)
    add_device(app)
    sent = len(outbox)
    browser = app.test_client()
    login(browser)
    assert browser.get("/quizzes").status_code == 200 and len(outbox) == sent
    page = browser.get("/account/security").get_data(as_text=True)
    assert "password alone is enough" in page
    confirm(app, client)
    page = browser.get("/account/security").get_data(as_text=True)
    assert "with a code we e-mail you" in page and "password alone is enough" not in page


def test_without_face_id_nothing_changes(app, client, outbox):
    """Neither Face ID nor the authenticator app: the password logs in as before."""
    register(client)
    confirm(app, client)
    sent = len(outbox)
    browser = app.test_client()
    login(browser)
    assert browser.get("/quizzes").status_code == 200
    assert not any("login code" in mail["subject"] for mail in outbox[sent:])


def test_a_new_code_replaces_the_old_one_and_there_is_a_limit(face_id, outbox):
    """Send again: only the newest code works, and nobody can flood the mailbox."""
    browser = face_id.test_client()
    login(browser)
    first = code_in(outbox)
    post(browser, "/login/2fa/resend", page="/login/2fa")
    second = code_in(outbox)
    if first != second:  # one in a million they are the same
        enter(browser, first)
        assert browser.get("/quizzes").status_code == 302
    enter(browser, second)
    assert browser.get("/quizzes").status_code == 200
    flood = face_id.test_client()
    sent = len(outbox)
    for _ in range(8):
        login(flood)
    assert len(outbox) - sent == 3  # five in 15 minutes, two were sent above


def test_a_code_expires_and_belongs_to_one_user(face_id, outbox, monkeypatch):
    """Ten minutes later it is worthless, and it never fits another account."""
    other = face_id.test_client()
    register(other, "bob", "bob@example.org")
    confirm(face_id, other)
    add_device(face_id, "bob")
    alice, bob = face_id.test_client(), face_id.test_client()
    login(alice)
    code = code_in(outbox)
    login(bob, "bob")
    if code_in(outbox) != code:
        enter(bob, code)
        assert bob.get("/quizzes").status_code == 302
    real = time.time
    monkeypatch.setattr(time, "time", lambda: real() + 601)
    assert alice.get("/login/2fa").headers["Location"].endswith("/login")
    assert alice.get("/quizzes").status_code == 302


def test_five_wrong_mailed_codes_lock_the_step(face_id, outbox):
    """Trying out codes stops after five; then even the right one is refused for a while."""
    browser = face_id.test_client()
    login(browser)
    code = code_in(outbox)
    for _ in range(5):
        enter(browser, not_code(code))
    assert enter(browser, code).status_code == 429
    assert browser.get("/quizzes").status_code == 302
