"""Face ID sign-in (web/passkey.py). Needs the ``webauthn`` library, as the site does."""
import json
import time
from types import SimpleNamespace

import pytest  # pylint: disable=import-error

pytest.importorskip("webauthn")

# pylint: disable=wrong-import-position
from test_web import PASSWORD, db_of, post, register, repo_of, token  # noqa: E402
from web import passkey  # noqa: E402


@pytest.fixture(name="client")
def client_fixture(app):
    """A browser with an empty cookie jar (the same as in test_web.py)."""
    return app.test_client()


def test_a_passkey_counter_must_count_up():
    """A counter that stands still or goes back means a copied key; zero counters are allowed."""
    assert passkey.counter_moved_on(0, 0)
    assert passkey.counter_moved_on(0, 5)
    assert passkey.counter_moved_on(5, 6)
    assert not passkey.counter_moved_on(5, 5)
    assert not passkey.counter_moved_on(5, 0)


def test_devices_are_kept_per_user(app, client):
    """A device is stored with its public key only, listed for its owner and removable by it."""
    register(client, "alice")
    users = repo_of(app)
    alice = users.users.by_name("alice")["id"]
    devices = [("cred-1", "key-1", 0), ("cred-2", "key-2", 3)]
    for cred, key, count in devices:
        users.passkeys.add(alice, {"cred_id": cred, "public_key": key, "sign_count": count,
                                   "name": "Added today", "created": "2026-12-21T16:00:00"})
    keys = users.passkeys.for_user(alice)
    assert [row["cred_id"] for row in keys] == ["cred-1", "cred-2"]
    assert users.passkeys.by_credential("cred-2")["sign_count"] == 3
    users.passkeys.set_sign_count(keys[0]["id"], 7)
    assert users.passkeys.by_credential("cred-1")["sign_count"] == 7
    users.passkeys.delete(alice + 1, keys[0]["id"])  # somebody else's id: nothing happens
    assert len(users.passkeys.for_user(alice)) == 2
    users.passkeys.delete(alice, keys[0]["id"])
    assert [row["cred_id"] for row in users.passkeys.for_user(alice)] == ["cred-2"]


def test_adding_a_passkey_needs_the_password(client):
    """The Account page's first step refuses a wrong password and gives no options."""
    register(client, "bob")
    response = post(client, "/account/passkey/options", {"current": "wrong-password"},
                    page="/account/")
    assert response.status_code == 400
    assert "not right" in response.get_json()["error"]
    response = post(client, "/account/passkey/options", {"current": PASSWORD}, page="/account/")
    assert response.status_code == 200
    assert "challenge" in response.get_json()


def test_sign_in_with_an_unknown_passkey_fails_and_the_challenge_is_used_once(client):
    """An unknown device is refused, and the challenge cannot be tried a second time."""
    token(client, "/login")  # the session gets its token from the login page
    options = post(client, "/login/passkey/options", {})
    assert options.status_code == 200
    assert "challenge" in options.get_json()
    fake = {"id": "AAAA", "rawId": "AAAA", "type": "public-key",
            "response": {"clientDataJSON": "AAAA", "authenticatorData": "AAAA",
                         "signature": "AAAA", "userHandle": None},
            "clientExtensionResults": {}}
    first = post(client, "/login/passkey", {"credential": json.dumps(fake)})
    assert first.status_code == 401
    assert passkey.SIGN_IN_FAILED in first.get_json()["error"]
    second = post(client, "/login/passkey", {"credential": json.dumps(fake)})
    assert second.status_code == 401
    assert "too long" in second.get_json()["error"]


def face_id(client, monkeypatch, count):
    """Sign in with the stored device "cred"; the library's own checks are taken as passed."""
    monkeypatch.setattr(passkey, "parse_authentication_credential_json",
                        lambda _text: SimpleNamespace(raw_id=b"cred"))
    monkeypatch.setattr(passkey, "verify_authentication_response",
                        lambda **_checks: SimpleNamespace(new_sign_count=count))
    csrf = token(client)
    with client.session_transaction() as session:
        session[passkey.CHALLENGE] = {"kind": "login", "value": "AAAA", "time": time.time()}
    return client.post("/login/passkey", data={"_csrf": csrf, "credential": "{}"})


def test_face_id_opens_the_admin_pages_but_not_a_closed_door(app, client, monkeypatch):
    """Face ID counts as the extra sign-in; a disabled account or a locked site still refuses."""
    register(client, "alice")
    repo, conn = repo_of(app), db_of(app)
    alice = repo.users.by_name("alice")["id"]
    conn.execute("UPDATE users SET role = 'admin'")
    conn.commit()
    repo.passkeys.add(alice, {"cred_id": passkey.bytes_to_base64url(b"cred"), "sign_count": 0,
                              "public_key": "AAAA", "name": "Added today",
                              "created": "2026-12-21T16:00:00"})
    phone = app.test_client()
    assert face_id(phone, monkeypatch, 0).status_code == 200
    assert phone.get("/admin/").status_code == 200
    repo.admin.set_disabled(alice, "admin", True)
    refused = face_id(app.test_client(), monkeypatch, 0)
    assert refused.status_code == 403 and "disabled" in refused.get_json()["error"]
    repo.admin.set_disabled(alice, "admin", False)
    repo.admin.set_setting("locked", "1")
    app.extensions.pop("switches", None)
    refused = face_id(app.test_client(), monkeypatch, 0)
    assert refused.status_code == 403 and "maintenance" in refused.get_json()["error"]


def test_a_copied_passkey_is_refused(app, client, monkeypatch):
    """A counter that stands still ends the sign-in with the ordinary message."""
    register(client, "alice")
    alice = repo_of(app).users.by_name("alice")["id"]
    repo_of(app).passkeys.add(alice, {"cred_id": passkey.bytes_to_base64url(b"cred"),
                                      "public_key": "AAAA", "sign_count": 5, "name": "Added today",
                                      "created": "2026-12-21T16:00:00"})
    assert face_id(app.test_client(), monkeypatch, 5).status_code == 401
    assert face_id(app.test_client(), monkeypatch, 6).status_code == 200
