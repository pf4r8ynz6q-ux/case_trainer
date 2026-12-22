"""Invitations for admins (web/invites.py): sent by a super user, used once, for ten minutes."""
import re
import time

import pytest  # pylint: disable=import-error

from test_panel import ALICE, HELPER, ROOT, flip, sign_in
from test_panel import staffed_fixture  # noqa: F401  pylint: disable=unused-import
from test_web import PASSWORD, db_of, post, repo_of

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
    assert "nora has created an admin account" in note["body"] and NEW in note["body"]
    assert "disable the account" in note["body"] and "reset your password" not in note["body"]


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
                                ("nora", {"password": "short", "confirm": "short"}, "at least 10"),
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
    """Nonsense is refused; an address that has an account leads to that account."""
    answer = invite(root, "nonsense")
    assert answer.status_code == 400 and 'value="nonsense"' in answer.get_data(as_text=True)
    data = repo_of(staffed).users
    data.set_email(data.by_name(ALICE)["id"], "alice@example.org")
    answer = invite(root, "Alice@example.org")
    assert answer.headers["Location"].endswith(f"/admin/users/{data.by_name(ALICE)['id']}")
    assert "already has an account" in root.get("/admin/").get_data(as_text=True)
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
