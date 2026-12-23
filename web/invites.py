"""Invitations for admins: nobody becomes an admin without opening a link sent by e-mail.

A super user sends the link from the admin pages. It works once and for ten minutes
(``mailing.TTL``), also while registration is closed.

* The address belongs to an account: its user opens the link, logs in and accepts. It takes the
  mailbox and the account, so a mistyped address or a borrowed one gives nobody any rights.
* The address is new: whoever opens the link creates an account that is an admin from the start.

The address counts as confirmed afterwards, because the link came from that mailbox. A link stops
working when the super user cancels it, sends a new one to the same address, or is no longer a
super user. (On a site without e-mail ``panel.role`` gives the rights directly.)

The new admin still needs a passkey or an authenticator app before the admin pages open
(``panel.staff_only``), and is taken to the settings for that straight away.
"""
import secrets
import time

from flask import Blueprint, flash, g, redirect, render_template, request, url_for

from web import mailing, welcome
from web.auth import account_problem, create_user, has_second_factor, log_in
from web.db import get_repo
from web.mailer import valid_address
from web.panel import staff_only, write_log

bp = Blueprint("invites", __name__)
MINUTES = mailing.TTL["invite"] // 60


# ---------- for super users ----------
def _send(address, owner):
    """Store a new invitation, e-mail its link and write it down. ``owner`` = the account that
    has this address, or None."""
    token, now = secrets.token_urlsafe(32), time.time()
    get_repo().invites.add({"email": address, "token_hash": mailing.hash_token(token),
                            "sender_id": g.user["id"], "expires": now + mailing.TTL["invite"]},
                           now)
    mailing.send_invite(address, g.user["username"], token, owner)
    write_log("sent an admin link to", owner["username"] if owner else address)
    flash(f"The link is on its way to {address}. It works for {MINUTES} minutes."
          + (f" {owner['username']} becomes an admin after opening it and logging in."
             if owner else ""), "info")


@bp.route("/admin/invite", methods=["GET", "POST"])
@staff_only("super")
def invite():
    """Send a link; below, the ones that still work."""
    address, status = request.form.get("email", "").strip(), 200
    if request.method == "POST" and mailing.mail_on():
        owner = get_repo().users.by_email(address) if address else None
        if owner and (owner["disabled"] or owner["role"] != "user"):
            flash(f"{owner['username']} is " + ("disabled. Enable the account first."
                  if owner["disabled"] else "an admin already."), "error")
            return redirect(url_for("panel.user", user_id=owner["id"]))
        if valid_address(address):
            _send(address, owner)
            return redirect(url_for("invites.invite"))
        flash("That e-mail address does not look right.", "error")
        status = 400
    return render_template("admin_invite.html", rows=get_repo().invites.waiting(time.time()),
                           address=address, minutes=MINUTES), status


@bp.post("/admin/invite/<int:invite_id>/cancel")
@staff_only("super")
def cancel(invite_id):
    """Make a link useless before its time is up."""
    data = get_repo().invites
    address = {row["id"]: row["email"] for row in data.waiting(time.time())}.get(invite_id)
    if address and data.take(invite_id):
        write_log("canceled the admin link for", address)
        flash(f"The link for {address} does not work any more.", "info")
    else:
        flash("That link was already used, or its time was up.", "error")
    return redirect(url_for("invites.invite"))


# ---------- for the person invited ----------
def _gone():
    """The page for a link that has run out, was used or never existed."""
    return render_template(
        "message.html", title="This link is no longer valid",
        text=f"An admin link works once and for {MINUTES} minutes. Ask the person who invited "
             "you for a new one."), 400


def _give_rights(user_id, found, said):
    """Make the account an admin, write it down (``said``) and tell the sender. The account."""
    repo = get_repo()
    repo.users.verify_email(user_id, found["email"])
    repo.admin.set_role(user_id, "user", "admin")
    g.user = repo.users.by_id(user_id)
    write_log(said, found["sender"])
    mailing.notify(repo.users.by_id(found["sender_id"]), "your admin link was used", [
        f"{g.user['username']} is an admin now. The link went to {found['email']}."],
        "If you do not know who that is, disable the account on the admin pages.")
    welcome.send(g.user)
    return g.user


def _next_step(user):
    """Where a new admin goes: the admin pages, or first the settings for the second factor."""
    name = user["username"]
    if has_second_factor(user):
        flash(f"{name}, you are an admin now.", "info")
        return redirect(url_for("panel.home"))
    flash(f"Welcome, {name}. You are an admin now. One more step: turn on a passkey or two-factor "
          "login on this page. The admin pages open only with one of them.", "info")
    return redirect(url_for("account.security"))


def _accept(found, owner):
    """The address belongs to an account. Its user has to be logged in to accept."""
    mine = g.user is not None and g.user["id"] == owner["id"]
    if owner["disabled"] or owner["role"] != "user":
        return _gone()
    if request.method == "POST" and mine:
        if not get_repo().invites.take(found["id"]):  # used in another window at the same moment
            return _gone()
        return _next_step(_give_rights(owner["id"], found, "accepted the admin link of"))
    return render_template("join_account.html", invite=found, owner=owner, mine=mine)


def _create(found):
    """The address is new: create an account that is an admin, and log it in."""
    user = create_user(get_repo().users, request.form["username"].strip(),
                       request.form["password"], found["email"])
    user = _give_rights(user["id"], found, "signed up as an admin, invited by")
    mailing.login_alert(user)  # records this browser; the first one sends nothing
    log_in(user)
    return _next_step(user)


@bp.route("/join/<token>", methods=["GET", "POST"])
def join(token):
    """What the link in the e-mail opens."""
    data = get_repo().invites
    found = data.find(mailing.hash_token(token), time.time())
    if found is None:
        return _gone()
    owner = get_repo().users.by_email(found["email"])
    if owner:
        return _accept(found, owner)
    if request.method == "POST":
        problem = account_problem(request.form, found["email"], "admin")
        if problem:
            flash(problem, "error")
        elif not data.take(found["id"]):
            return _gone()
        else:
            return _create(found)
    return render_template("join.html", invite=found, username=request.form.get("username", ""))
