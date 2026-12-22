"""Admin pages (web/panel.py): roles, disabled accounts, site switches and the extra sign-in."""
import re
import time

import pytest  # pylint: disable=import-error

from test_web import PASSWORD, db_of, post, register, repo_of
from web import admin, totp

ROOT, HELPER, ALICE = "root", "helper", "alice"


def sign_in(app, name, strong=True):
    """A browser logged in as ``name``; ``strong`` = through the authenticator app."""
    client = app.test_client()
    post(client, "/login", {"username": name, "password": PASSWORD})
    if strong:
        user = repo_of(app).users.by_name(name)
        repo_of(app).users.accept_totp(user["id"], 0)  # the same code may be used again here
        code = totp.code_at(user["totp_secret"], int(time.time()) // 30)
        post(client, "/login/2fa", {"code": code}, page="/login/2fa")
    return client


def uid(app, name):
    """The id of an account."""
    return repo_of(app).users.by_name(name)["id"]


def role_of(app, name):
    """(role, disabled) as stored."""
    row = repo_of(app).users.by_name(name)
    return row["role"], row["disabled"]


@pytest.fixture(name="staffed")
def staffed_fixture(app):
    """The site with a super user, an admin (both with an authenticator app) and a user."""
    for name, role in ((ROOT, "super"), (HELPER, "admin"), (ALICE, "user")):
        register(app.test_client(), name)
        conn = db_of(app)
        conn.execute("UPDATE users SET role = ? WHERE username = ?", (role, name))
        conn.commit()
        if role != "user":
            repo_of(app).users.set_totp(uid(app, name), totp.new_secret(), True)
        if role == "admin":  # admins need a confirmed address
            repo_of(app).users.set_email(uid(app, name), f"{name}@example.org", verified=True)
    return app


def act(client, app, name, action, **fields):
    """Press a button on the page of an account."""
    return post(client, f"/admin/users/{uid(app, name)}/{action}", fields, page="/account/")


def promote(app, name):
    """Make a user an admin (on the site this takes a link, see tests/test_invites.py)."""
    assert repo_of(app).admin.set_role(uid(app, name), "user", "admin")


def flip(client, name, value, **fields):
    """Use one of the site switches."""
    return post(client, f"/admin/switch/{name}", {"on": value, **fields}, page="/account/")


# ---------- who gets in ----------
def test_admin_pages_do_not_exist_for_ordinary_users(staffed):
    """A visitor is sent to the login; a user gets 'not found' on pages and buttons alike."""
    assert "/login" in staffed.test_client().get("/admin/").headers["Location"]
    alice = sign_in(staffed, ALICE, strong=False)
    for path in ("/admin/", "/admin/users", "/admin/log", f"/admin/users/{uid(staffed, ROOT)}"):
        assert alice.get(path).status_code == 404
    assert act(alice, staffed, HELPER, "disable").status_code == 404
    assert flip(alice, "registration", "0").status_code == 404
    assert post(alice, "/admin/clear-everyone", page="/account/").status_code == 404
    assert "/admin/" not in alice.get("/quizzes").get_data(as_text=True)
    assert "/admin/" in sign_in(staffed, HELPER).get("/quizzes").get_data(as_text=True)


def test_password_alone_does_not_open_the_admin_pages(app):
    """An admin needs an authenticator app or Face ID, and must have used it to sign in."""
    client = app.test_client()
    register(client, ROOT)
    admin_row = uid(app, ROOT)
    conn = db_of(app)
    conn.execute("UPDATE users SET role = 'super' WHERE id = ?", (admin_row,))
    conn.commit()
    page = client.get("/admin/")
    assert page.status_code == 403 and "Set up one of them first" in page.get_data(as_text=True)
    repo_of(app).passkeys.add(admin_row, {"cred_id": "c1", "public_key": "k", "sign_count": 0,
                                          "name": "Added today", "created": "2026-12-21"})
    page = client.get("/admin/")
    assert page.status_code == 403 and "signed in with your password" in page.get_data(as_text=True)
    # with the password only, the real device cannot be swapped for another one
    key = repo_of(app).passkeys.for_user(admin_row)[0]["id"]
    post(client, f"/account/passkey/{key}/delete", page="/account/")
    assert len(repo_of(app).passkeys.for_user(admin_row)) == 1
    assert post(client, "/account/passkey/options", {"current": PASSWORD},
                page="/account/").status_code == 403
    post(client, "/account/2fa/start", page="/account/")
    assert repo_of(app).users.by_id(admin_row)["totp_secret"] is None


def test_setting_up_the_authenticator_app_opens_the_pages_at_once(app):
    """The code typed at set-up counts; a changed password does not take that away."""
    client = app.test_client()
    register(client, ROOT)
    conn = db_of(app)
    conn.execute("UPDATE users SET role = 'super'")
    conn.commit()
    post(client, "/account/2fa/start", page="/account/")
    secret = repo_of(app).users.by_name(ROOT)["totp_secret"]
    code = totp.code_at(secret, int(time.time()) // 30)
    post(client, "/account/2fa/enable", {"code": code}, page="/account/2fa")
    assert client.get("/admin/").status_code == 200
    new = "an entirely new passphrase"
    post(client, "/account/password", {"current": PASSWORD, "new": new, "confirm": new},
         page="/account/security")
    assert client.get("/admin/").status_code == 200


# ---------- one extra sign-in at a time ----------
def add_device(app, name):
    """Store a Face ID device for an account."""
    repo_of(app).passkeys.add(uid(app, name), {
        "cred_id": f"cred-{name}", "public_key": "k", "sign_count": 0, "name": "Added today",
        "created": "2026-12-21"})


def test_two_factor_login_waits_until_face_id_is_off(app, client):
    """With Face ID on, two-factor login cannot be started or finished; switching off frees it."""
    register(client, ALICE)
    add_device(app, ALICE)
    page = client.get("/account/security").get_data(as_text=True)
    assert "On for 1 device." in page and "turn the passkey off first" in page
    post(client, "/account/2fa/start", page="/account/")
    assert repo_of(app).users.by_name(ALICE)["totp_secret"] is None
    assert client.get("/account/2fa").status_code == 302
    repo_of(app).users.set_totp(uid(app, ALICE), totp.new_secret(), False)  # started before
    secret = repo_of(app).users.by_name(ALICE)["totp_secret"]
    code = totp.code_at(secret, int(time.time()) // 30)
    post(client, "/account/2fa/enable", {"code": code}, page="/account/")
    assert not repo_of(app).users.by_name(ALICE)["totp_enabled"]
    post(client, "/account/passkey/off", page="/account/")
    assert repo_of(app).passkeys.for_user(uid(app, ALICE)) == []
    post(client, "/account/2fa/enable", {"code": code}, page="/account/")
    assert repo_of(app).users.by_name(ALICE)["totp_enabled"]


def test_face_id_waits_until_two_factor_login_is_off(staffed):
    """With two-factor login on, no device can be added, whatever the page shows."""
    helper = sign_in(staffed, HELPER)
    page = helper.get("/account/security").get_data(as_text=True)
    assert "turn two-factor login off first" in page and "data-passkey-add" not in page
    reply = post(helper, "/account/passkey/options", {"current": PASSWORD}, page="/account/")
    assert reply.status_code == 403 and "two-factor" in reply.get_json()["error"]


def test_whoever_has_both_can_turn_off_either(staffed):
    """Accounts from before the rule keep working and get both switches."""
    add_device(staffed, HELPER)
    helper = sign_in(staffed, HELPER)
    page = helper.get("/account/security").get_data(as_text=True)
    assert "Both are on from before" in page and page.count('aria-checked="true"') == 2
    post(helper, "/account/passkey/off", page="/account/")
    assert repo_of(staffed).passkeys.for_user(uid(staffed, HELPER)) == []
    assert helper.get("/admin/").status_code == 200  # still has the authenticator app


def test_a_password_alone_cannot_turn_an_admins_face_id_off(app, client):
    """Otherwise a stolen admin password could replace the device with another one."""
    register(client, ROOT)
    add_device(app, ROOT)
    conn = db_of(app)
    conn.execute("UPDATE users SET role = 'super'")
    conn.commit()
    post(client, "/account/passkey/off", page="/account/")
    assert len(repo_of(app).passkeys.for_user(uid(app, ROOT))) == 1


# ---------- accounts ----------
def test_disabled_account_is_logged_out_and_cannot_return(staffed):
    """Disabling ends open sessions, refuses the right password and the reset link."""
    alice = sign_in(staffed, ALICE, strong=False)
    helper = sign_in(staffed, HELPER)
    assert alice.get("/quizzes").status_code == 200
    assert act(helper, staffed, ALICE, "disable").status_code == 302
    assert role_of(staffed, ALICE) == ("user", 1)
    assert alice.get("/quizzes").status_code == 302
    again = post(alice, "/login", {"username": ALICE, "password": PASSWORD})
    assert again.status_code == 403 and "disabled" in again.get_data(as_text=True)
    wrong = post(alice, "/login", {"username": ALICE, "password": "not this one"})
    assert "disabled" not in wrong.get_data(as_text=True)  # not said to a stranger
    act(helper, staffed, ALICE, "enable")
    assert sign_in(staffed, ALICE, strong=False).get("/quizzes").status_code == 200


def test_no_reset_link_for_a_disabled_account(staffed):
    """The forgot-password form sends nothing, and a link sent earlier stops working."""
    users, outbox = repo_of(staffed).users, staffed.extensions["mailer"].outbox
    users.set_email(uid(staffed, ALICE), "alice@example.org", verified=True)
    visitor = staffed.test_client()
    post(visitor, "/forgot", {"email": "alice@example.org"}, page="/forgot")
    link = outbox[-1]["body"].split("https://trainer.example.org")[1].split()[0]
    assert visitor.get(link).status_code == 200
    act(sign_in(staffed, HELPER), staffed, ALICE, "disable")
    assert visitor.get(link).status_code == 400
    sent = len(outbox)
    post(visitor, "/forgot", {"email": "alice@example.org"}, page="/forgot")
    assert len(outbox) == sent


def test_an_admin_cannot_touch_staff_or_use_super_rights(staffed):
    """Admins act on ordinary users only; nobody acts on a super user or on themselves."""
    helper, root = sign_in(staffed, HELPER), sign_in(staffed, ROOT)
    for name in (ROOT, HELPER):
        assert act(helper, staffed, name, "disable").status_code == 403
    assert act(root, staffed, ROOT, "disable").status_code == 403
    promote(staffed, ALICE)  # a second admin is out of reach for the first one, too
    assert act(helper, staffed, ALICE, "disable").status_code == 403
    act(root, staffed, ALICE, "role")
    for action in ("role", "clear", "delete"):
        assert act(helper, staffed, ALICE, action, current=PASSWORD,
                   confirm=ALICE).status_code == 404
    assert flip(helper, "locked", "1").status_code == 403
    assert post(helper, "/admin/clear-everyone", {"current": PASSWORD, "confirm": "clear everyone"},
                page="/account/").status_code == 404
    assert [role_of(staffed, name) for name in (ROOT, HELPER, ALICE)] == [
        ("super", 0), ("admin", 0), ("user", 0)]
    page = helper.get("/admin/").get_data(as_text=True)
    assert "Lock the site" not in page and "clear everyone" not in page


def test_super_user_disables_and_removes_admins(staffed):
    """Rights change at once, also for somebody who is logged in."""
    root, helper = sign_in(staffed, ROOT), sign_in(staffed, HELPER)
    promote(staffed, ALICE)
    assert helper.get("/admin/").status_code == 200
    act(root, staffed, HELPER, "role")
    assert role_of(staffed, HELPER) == ("user", 0) and helper.get("/admin/").status_code == 404
    act(root, staffed, ALICE, "disable")
    assert role_of(staffed, ALICE) == ("admin", 1)


def add_run(app, name):
    """One finished round for an account."""
    repo_of(app).learning.add_run(uid(app, name), {
        "quiz": "200_cases_mixed", "lang": "de", "ts": "2026-12-21T10:00:00", "score": 1,
        "total": 1, "items": []}, False)


def test_clear_and_delete_need_password_and_typed_name(staffed):
    """Nothing happens on a wrong password or word, or while the account is not disabled."""
    root, alice = sign_in(staffed, ROOT), uid(staffed, ALICE)
    add_run(staffed, ALICE)
    add_run(staffed, HELPER)
    act(root, staffed, ALICE, "clear", current="wrong password", confirm=ALICE)
    act(root, staffed, ALICE, "clear", current=PASSWORD, confirm="bob")
    assert len(repo_of(staffed).learning.runs_of(alice)) == 1
    act(root, staffed, ALICE, "clear", current=PASSWORD, confirm=ALICE)
    assert repo_of(staffed).learning.runs_of(alice) == []
    assert len(repo_of(staffed).learning.runs_of(uid(staffed, HELPER))) == 1
    act(root, staffed, ALICE, "delete", current=PASSWORD, confirm=ALICE)
    assert repo_of(staffed).users.by_name(ALICE)  # still enabled, so not deleted
    act(root, staffed, ALICE, "disable")
    add_run(staffed, ALICE)
    act(root, staffed, ALICE, "delete", current=PASSWORD, confirm=ALICE)
    assert repo_of(staffed).users.by_name(ALICE) is None
    assert repo_of(staffed).learning.runs_of(alice) == []
    post(root, "/admin/clear-everyone", {"current": PASSWORD, "confirm": "clear everyone"},
         page="/account/")
    assert repo_of(staffed).learning.runs_of(uid(staffed, HELPER)) == []
    said = [(row["actor"], row["action"], row["target"])
            for row in repo_of(staffed).admin.recent_log(10)]
    assert said[0] == (ROOT, "cleared the learning data of everyone", "")
    assert (ROOT, "deleted", ALICE) in said and (ROOT, "disabled", ALICE) in said


def test_guessing_the_password_on_the_admin_page_is_slowed_down(staffed):
    """After five wrong passwords even the right one is refused for a while."""
    root = sign_in(staffed, ROOT)
    add_run(staffed, ALICE)
    for _ in range(5):
        act(root, staffed, ALICE, "clear", current="wrong password", confirm=ALICE)
    act(root, staffed, ALICE, "clear", current=PASSWORD, confirm=ALICE)
    assert len(repo_of(staffed).learning.runs_of(uid(staffed, ALICE))) == 1


def test_a_late_change_does_not_hit_a_promoted_account(staffed):
    """The stored role is checked again in the database, so races cannot disable a super user."""
    data, root = repo_of(staffed).admin, uid(staffed, ROOT)
    assert not data.set_disabled(root, "super", True)
    assert not data.set_disabled(uid(staffed, HELPER), "user", True)
    assert not data.set_role(root, "super", "user")
    assert not data.delete_disabled(uid(staffed, ALICE))
    assert role_of(staffed, ROOT) == ("super", 0)


# ---------- site switches ----------
def test_registration_and_login_switches(staffed):
    """Off means off for visitors; admins still get in and open sessions go on."""
    helper, alice = sign_in(staffed, HELPER), sign_in(staffed, ALICE, strong=False)
    visitor = staffed.test_client()
    flip(helper, "registration", "0")
    assert visitor.get("/register").status_code == 403
    assert "Create one" not in visitor.get("/login").get_data(as_text=True)
    flip(helper, "registration", "1")
    assert visitor.get("/register").status_code == 200
    flip(helper, "logins", "0")
    assert visitor.get("/register").status_code == 403
    refused = post(visitor, "/login", {"username": ALICE, "password": PASSWORD})
    assert refused.status_code == 403 and visitor.get("/quizzes").status_code == 302
    assert alice.get("/quizzes").status_code == 200
    assert sign_in(staffed, HELPER).get("/admin/").status_code == 200
    flip(helper, "logins", "1")
    assert sign_in(staffed, ALICE, strong=False).get("/quizzes").status_code == 200


def test_maintenance_lock_lets_only_the_super_user_in(staffed):
    """Everybody else sees the message, on every page; the super user can log in and unlock."""
    root, helper = sign_in(staffed, ROOT), sign_in(staffed, HELPER)
    flip(root, "locked", "1", note="Back at <b>eight</b>")
    for client in (helper, staffed.test_client()):
        for path in ("/", "/quizzes", "/register", "/forgot", "/admin/", "/no-such-page"):
            page = client.get(path)
            assert page.status_code == 503 and "Retry-After" in page.headers
            assert "Back at &lt;b&gt;eight" in page.get_data(as_text=True)
    refused = post(staffed.test_client(), "/login", {"username": ALICE, "password": PASSWORD})
    assert refused.status_code == 403
    assert root.get("/quizzes").status_code == 200
    again = sign_in(staffed, ROOT)
    assert again.get("/admin/").status_code == 200
    flip(again, "locked", "0")
    assert helper.get("/quizzes").status_code == 200


def test_switches_are_read_from_the_database_only_now_and_then(staffed):
    """Ordinary pages do not pay for the switches with an extra database call each time."""
    calls, data = [], type(repo_of(staffed).admin)
    original = data.site
    data.site = lambda self, now: calls.append(1) or original(self, now)
    try:
        staffed.extensions.pop("switches", None)
        client = staffed.test_client()
        for _ in range(5):
            client.get("/login")
    finally:
        data.site = original
    assert len(calls) == 1


def test_command_line_is_the_way_back_in(staffed, monkeypatch, capsys):
    """make-super, enable-user and unlock-site work on the database without the site."""
    monkeypatch.setattr(admin, "default_settings", lambda: {"D1": staffed.config["D1"]})
    monkeypatch.setattr(admin, "database_path", lambda: staffed.config["DATABASE"])
    repo_of(staffed).admin.set_setting("locked", "1")
    repo_of(staffed).admin.set_disabled(uid(staffed, HELPER), "admin", True)
    add_device(staffed, ROOT)
    for command in (["unlock-site"], ["enable-user", HELPER], ["make-super", ALICE],
                    ["make-user", ROOT], ["disable-2fa", ROOT], ["list-users"]):
        admin.main(command)
    root = repo_of(staffed).users.by_name(ROOT)  # a lost phone: both ways are off again
    assert not root["totp_enabled"] and repo_of(staffed).passkeys.for_user(root["id"]) == []
    assert "alice" in capsys.readouterr().out
    assert repo_of(staffed).admin.site(0)[0].get("locked") is None
    assert [role_of(staffed, name) for name in (ROOT, HELPER, ALICE)] == [
        ("user", 0), ("admin", 0), ("super", 0)]
    assert repo_of(staffed).admin.recent_log(1)[0]["actor"] == "command line"


# ---------- password managers ----------
def boxes(html):
    """[(form number, attributes)] of every box a password manager can see, in page order."""
    found = []
    for number, form in enumerate(re.split(r"<form\b", html)):
        for tag in re.findall(r"<input\b[^>]*>", form):
            if 'type="hidden"' not in tag:
                found.append((number, tag))
    return found


def test_only_logins_are_offered_to_password_managers(staffed):
    """A box that asks for no username, address, password or code tells password managers to stay
    away; a box for the current password says whose it is."""
    staffed.config["INVITE_CODE"] = "welcome"
    root = sign_in(staffed, ROOT)
    post(root, "/start/200_cases_mixed", page="/quizzes")
    pages = ["/admin/", "/admin/users", f"/admin/users/{uid(staffed, ALICE)}", "/account/data",
             "/quizzes", "/quiz"]
    seen = [(root, path) for path in pages] + [(staffed.test_client(), "/register")]
    marked = 0
    for client, path in seen:
        whose = {}  # form number: the username it names
        for number, tag in boxes(client.get(path).get_data(as_text=True)):
            kind = re.search(r'autocomplete="([^"]*)"', tag)
            kind = kind.group(1) if kind else ""
            if kind == "username" and " hidden" in tag:
                whose[number] = re.search(r'value="([^"]*)"', tag).group(1)
            elif kind == "current-password":
                assert whose.get(number) == ROOT, (path, tag)
            elif kind in ("", "off"):
                assert "data-1p-ignore" in tag, (path, tag)
                marked += 1
    assert marked >= 8
