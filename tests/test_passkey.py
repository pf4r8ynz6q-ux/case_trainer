"""Face ID sign-in (web/passkey.py). Needs the ``webauthn`` library, as the site does."""
import json

import pytest  # pylint: disable=import-error

pytest.importorskip("webauthn")

# pylint: disable=wrong-import-position
from test_web import PASSWORD, post, register, repo_of, token  # noqa: E402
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
