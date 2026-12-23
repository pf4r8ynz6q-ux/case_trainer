"""Invitations for admins (web/invites.py): sent by a super user, used once, for ten minutes."""
import re
import time

import pytest  # pylint: disable=import-error

from test_panel import ALICE, HELPER, ROOT, act, flip, sign_in, uid
from test_panel import staffed_fixture  # noqa: F401  pylint: disable=unused-import
from test_web import PASSWORD, db_of, post, repo_of
from web import totp

NEW = "new@example.org"


@pytest.fixture(name="root")
def root_fixture(staffed):
    """The super user at the admin pages."""
    return sign_in(staffed, ROOT)


@pytest.fixture(name="outbox")
def outbox_fixture(staffed):
    """The list of e-mails the site has sent."""
    return staffed.extensions["mailer"].outbox


def invite(client, address=NEW):
    """Send a link with the form of the admin page."""
    return post(client, "/admin/invite", {"email": address}, page="/account/")


def link(outbox, index=-1):
    """The path of the link in an invitation."""
    return re.search(r"https://trainer\.example\.org(/join/\S+)", outbox[index]["body"]).group(1)


def join(client, path, name="nora", **changes):
    """Fill in the form behind a link."""
    return post(client, path, {"username": name, "password": PASSWORD, "confirm": PASSWORD,
                               **changes}, page="/login")


def give_address(app, name, verified=False):
    """Give an account an e-mail address."""
    repo_of(app).users.set_email(uid(app, name), f"{name}@example.org", verified)


def role(app, name):
    """The stored role of an account, or None."""
    row = repo_of(app).users.by_name(name)
    return row and row["role"]


# ---------- the whole way ----------
def test_a_link_makes_an_admin(staffed, root, outbox):
    """From the form to the new account: confirmed address, admin role, log, e-mails."""
    page = root.get("/admin/invite").get_data(as_text=True)
    assert "None at the moment" in page
    assert "/admin/invite" in root.get("/admin/users").get_data(as_text=True)
    assert invite(root).status_code == 302
    page = root.get("/admin/invite").get_data(as_text=True)
    assert f"<strong>{NEW}</strong>" in page and "works for 10 minutes" in page
    message = outbox[-1]
    assert message["to"] == NEW and "root invites you" in message["body"]
    assert "within 10 minutes" in message["body"].replace("\n", " ")
    guest = staffed.test_client()
    page = guest.get(link(outbox)).get_data(as_text=True)
    assert NEW in page and "Create admin account" in page
    answer = join(guest, link(outbox))
    assert answer.headers["Location"].endswith("/account/security")
    user = repo_of(staffed).users.by_name("nora")
    assert (user["role"], user["email"], user["email_verified"]) == ("admin", NEW, 1)
    assert outbox[-1]["subject"].endswith("how the app works") and outbox[-1]["to"] == NEW
    page = guest.get("/account/security").get_data(as_text=True)
    assert "You are an admin now" in page
    log = root.get("/admin/log").get_data(as_text=True)
    assert "sent an admin link to" in log and "signed up as an admin, invited by" in log
    assert guest.get("/quizzes").status_code == 200


def test_the_new_admin_needs_a_second_factor(staffed, root, outbox):
    """The link alone does not open the admin pages."""
    invite(root)
    guest = staffed.test_client()
    join(guest, link(outbox))
    page = guest.get("/admin/")
    assert page.status_code == 403 and "Set up one of them first" in page.get_data(as_text=True)
    assert guest.get("/admin/invite").status_code == 404  # an admin, not a super user


def test_the_sender_is_told(staffed, root, outbox):
    """A super user with a confirmed address gets a note when the link was used."""
    data = repo_of(staffed).users
    data.set_email(data.by_name(ROOT)["id"], "root@example.org", verified=True)
    invite(root)
    join(staffed.test_client(), link(outbox))
    note = next(message for message in outbox if message["to"] == "root@example.org")
    assert "nora is an admin now" in note["body"] and NEW in note["body"]
    assert "disable the account" in note["body"] and "reset your password" not in note["body"]


# ---------- somebody who has an account ----------
def test_an_account_becomes_an_admin_only_through_the_link(staffed, root, outbox):
    """The button on the page of the account sends the link; the user logs in and accepts."""
    give_address(staffed, ALICE)
    page = root.get(f"/admin/users/{uid(staffed, ALICE)}").get_data(as_text=True)
    assert "Send admin link" in page and "Make admin" not in page
    assert act(root, staffed, ALICE, "role").status_code == 403  # the old way is closed
    invite(root, "Alice@example.org")
    assert role(staffed, ALICE) == "user"
    body = outbox[-1]["body"]
    assert body.startswith("Hello alice,") and "log in as alice to accept" in body
    guest, path = staffed.test_client(), link(outbox)
    page = guest.get(path).get_data(as_text=True)
    assert "Log in as alice first" in page and f'href="/login?next={path}"' in page
    answer = post(guest, f"/login?next={path}", {"username": ALICE, "password": PASSWORD})
    assert answer.headers["Location"].endswith(path) and role(staffed, ALICE) == "user"
    assert ">Accept</button>" in guest.get(path).get_data(as_text=True)
    assert role(staffed, ALICE) == "user"  # looking is not accepting
    answer = post(guest, path, page="/account/")
    assert answer.headers["Location"].endswith("/account/security")
    user = repo_of(staffed).users.by_name(ALICE)
    assert (user["role"], user["email_verified"]) == ("admin", 1)
    assert guest.get(path).status_code == 400
    assert "accepted the admin link of" in root.get("/admin/log").get_data(as_text=True)


def test_nobody_else_can_accept_for_an_account(staffed, root, outbox):
    """Having the link is not enough: it takes the account as well."""
    give_address(staffed, ALICE)
    invite(root, "alice@example.org")
    path = link(outbox)
    join(staffed.test_client(), path, "nora")  # not logged in: no new account either
    assert role(staffed, "nora") is None and role(staffed, ALICE) == "user"
    helper = sign_in(staffed, HELPER)
    page = helper.get(path).get_data(as_text=True)
    assert "You are logged in as helper" in page and ">Accept</button>" not in page
    post(helper, path, page="/account/")
    assert role(staffed, ALICE) == "user"


def test_an_account_with_a_second_factor_goes_straight_to_the_admin_pages(staffed, root, outbox):
    """Nothing is left to set up."""
    give_address(staffed, ALICE, verified=True)
    repo_of(staffed).users.set_totp(uid(staffed, ALICE), totp.new_secret(), True)
    alice = sign_in(staffed, ALICE)
    invite(root, "alice@example.org")
    answer = post(alice, link(outbox), page="/account/")
    assert answer.headers["Location"].endswith("/admin/")
    assert alice.get("/admin/").status_code == 200


def test_an_account_disabled_in_the_meantime_cannot_accept(staffed, root, outbox):
    """The link then leads nowhere."""
    give_address(staffed, ALICE)
    invite(root, "alice@example.org")
    act(root, staffed, ALICE, "disable")
    assert staffed.test_client().get(link(outbox)).status_code == 400


def test_without_an_address_the_page_says_what_is_missing(staffed, root):
    """No address, no link, no rights. Only a site without e-mail gives them directly."""
    page = root.get(f"/admin/users/{uid(staffed, ALICE)}").get_data(as_text=True)
    assert "has no e-mail address" in page and "Send admin link" not in page
    staffed.extensions["mailer"].mode = "off"
    page = root.get(f"/admin/users/{uid(staffed, ALICE)}").get_data(as_text=True)
    assert "Make admin" in page
    act(root, staffed, ALICE, "role")
    assert role(staffed, ALICE) == "admin"


# ---------- when a link does not work ----------
def test_a_link_works_once_and_for_ten_minutes(staffed, root, outbox):
    """Used up by the first account; too late after ten minutes, also with the form open."""
    invite(root)
    first = link(outbox)
    row = db_of(staffed).execute("SELECT * FROM invites").fetchone()
    assert 590 < row["expires"] - time.time() <= 600
    assert first.rsplit("/", 1)[1] not in str(tuple(row))  # only a hash is stored
    join(staffed.test_client(), first)
    guest = staffed.test_client()
    assert guest.get(first).status_code == 400
    assert join(guest, first, "otto").status_code == 400 and role(staffed, "otto") is None
    invite(root, "late@example.org")
    late = link(outbox)
    assert guest.get(late).status_code == 200
    conn = db_of(staffed)
    conn.execute("UPDATE invites SET expires = ?", (time.time() - 1,))
    conn.commit()
    answer = join(guest, late, "otto")
    assert answer.status_code == 400 and "no longer valid" in answer.get_data(as_text=True)
    assert role(staffed, "otto") is None
    assert "<strong>late@example.org" not in root.get("/admin/invite").get_data(as_text=True)
    assert guest.get("/join/nonsense").status_code == 400


def test_a_new_link_or_cancel_ends_the_old_one(staffed, root, outbox):
    """One open link per address; others are not touched."""
    invite(root)
    invite(root, "NEW@example.org")
    invite(root, "other@example.org")
    old, new, other = (link(outbox, index) for index in (-3, -2, -1))
    guest = staffed.test_client()
    assert [guest.get(path).status_code for path in (old, new, other)] == [400, 200, 200]
    row = db_of(staffed).execute("SELECT id FROM invites WHERE email = ?",
                                 ("other@example.org",)).fetchone()
    post(root, f"/admin/invite/{row['id']}/cancel", page="/account/")
    assert [guest.get(path).status_code for path in (new, other)] == [200, 400]
    post(root, f"/admin/invite/{row['id']}/cancel", page="/account/")
    assert "already used" in root.get("/admin/invite").get_data(as_text=True)
    assert "canceled the admin link for" in root.get("/admin/log").get_data(as_text=True)


@pytest.mark.parametrize("change", ["role = 'admin'", "disabled = 1"])
def test_a_link_is_worth_as_much_as_its_sender(staffed, root, outbox, change):
    """Somebody who is no longer a super user cannot let anybody in."""
    invite(root)
    conn = db_of(staffed)
    conn.execute(f"UPDATE users SET {change} WHERE username = ?", (ROOT,))
    conn.commit()
    assert staffed.test_client().get(link(outbox)).status_code == 400


def test_mistakes_in_the_form_do_not_use_the_link_up(staffed, root, outbox):
    """The usual rules for names and passwords; the name stays in the form."""
    invite(root)
    guest, path = staffed.test_client(), link(outbox)
    for name, changes, said in (("nora", {"confirm": "something else"}, "two passwords differ"),
                                ("nora", {"password": "short", "confirm": "short"}, "at least 15"),
                                (ALICE, {}, "username is taken"), ("n o", {}, "3-30 letters")):
        page = join(guest, path, name, **changes).get_data(as_text=True)
        assert said in page and f'value="{name}"' in page
    assert join(guest, path).status_code == 302 and role(staffed, "nora") == "admin"


# ---------- who may send, and to whom ----------
def test_only_super_users_send_links(staffed, root, outbox):
    """Admins and users do not get the page, nor the button."""
    for name in (HELPER, ALICE):
        client = sign_in(staffed, name, strong=name == HELPER)
        assert client.get("/admin/invite").status_code == 404
        assert invite(client).status_code == 404
        assert post(client, "/admin/invite/1/cancel", page="/account/").status_code == 404
    page = sign_in(staffed, HELPER).get("/admin/users").get_data(as_text=True)
    assert "Invite an admin" not in page and not outbox
    with root.session_transaction() as session:
        session["strong"] = False  # logged in with the password only
    assert invite(root).status_code == 403 and not outbox


def test_addresses_are_checked(staffed, root, outbox):
    """Nonsense is refused, and so are accounts that are admins already or disabled."""
    answer = invite(root, "nonsense")
    assert answer.status_code == 400 and 'value="nonsense"' in answer.get_data(as_text=True)
    for name, said in ((HELPER, "an admin already"), (ALICE, "Enable the account first")):
        give_address(staffed, name)
        act(root, staffed, ALICE, "disable")
        answer = invite(root, f"{name}@example.org")
        assert answer.headers["Location"].endswith(f"/admin/users/{uid(staffed, name)}")
        assert said in root.get("/admin/").get_data(as_text=True)
    assert not outbox


def test_registration_closed_does_not_stop_a_link(staffed, root, outbox):
    """The super user has decided about this person already."""
    flip(root, "registration", "0")
    invite(root)
    guest = staffed.test_client()
    assert guest.get("/register").status_code == 403
    assert join(guest, link(outbox)).status_code == 302 and role(staffed, "nora") == "admin"


def test_without_e_mail_there_is_only_an_explanation(staffed, root):
    """The page says what to do instead."""
    staffed.extensions["mailer"].mode = "off"
    page = root.get("/admin/invite").get_data(as_text=True)
    assert "cannot send e-mail" in page and 'type="email"' not in page
    invite(root)
    assert db_of(staffed).execute("SELECT COUNT(*) FROM invites").fetchone()[0] == 0


def test_a_browser_that_is_logged_in_changes_to_the_new_account(root, outbox):
    """The page says so before it happens."""
    invite(root)
    assert "You are logged in as root" in root.get(link(outbox)).get_data(as_text=True)
    join(root, link(outbox))
    assert "nora" in root.get("/account/").get_data(as_text=True)


def test_an_admin_keeps_a_confirmed_address(staffed):
    """Without one the admin pages are closed; a super user cannot be locked out like this."""
    data, helper = repo_of(staffed).users, sign_in(staffed, HELPER)
    assert helper.get("/admin/").status_code == 200
    for address, said in ((None, "Add an address"), ("other@example.org", "Open the link we sent")):
        data.set_email(uid(staffed, HELPER), address)
        page = helper.get("/admin/")
        assert page.status_code == 403 and said in page.get_data(as_text=True)
        assert flip(helper, "registration", "0").status_code == 403
    staffed.extensions["mailer"].mode = "off"
    assert helper.get("/admin/").status_code == 200
    staffed.extensions["mailer"].mode = "memory"
    data.verify_email(uid(staffed, HELPER), "other@example.org")
    assert helper.get("/admin/").status_code == 200
    assert not data.by_name(ROOT)["email"]
    assert sign_in(staffed, ROOT).get("/admin/").status_code == 200
