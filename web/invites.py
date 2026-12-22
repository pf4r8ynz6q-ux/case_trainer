"""Invitations for admins: a link by e-mail that lets somebody create an admin account.

A super user sends the link from the admin pages. It works once and for ten minutes
(``mailing.TTL``), also while registration is closed. Whoever opens it chooses a name and a
password. The address counts as confirmed, because the link came from that mailbox. A link stops
working when the super user cancels it, sends a new one to the same address, or is no longer a
super user.

The new admin still needs a passkey or an authenticator app before the admin pages open
(``panel.staff_only``), and is taken to the settings for that straight away.
"""
import secrets
import time

from flask import Blueprint, flash, g, redirect, render_template, request, url_for

from web import mailing, welcome
from web.auth import account_problem, create_user, email_problem, log_in
from web.db import get_repo
from web.mailer import valid_address
from web.panel import staff_only, write_log

bp = Blueprint("invites", __name__)
MINUTES = mailing.TTL["invite"] // 60


# ---------- for super users ----------
def _send(address):
    """Store a new invitation, e-mail its link and write it down."""
    token, now = secrets.token_urlsafe(32), time.time()
    get_repo().invites.add({"email": address, "token_hash": mailing.hash_token(token),
                            "sender_id": g.user["id"], "expires": now + mailing.TTL["invite"]},
                           now)
    mailing.send_invite(address, g.user["username"], token)
    write_log("sent an admin link to", address)


@bp.route("/admin/invite", methods=["GET", "POST"])
@staff_only("super")
def invite():
    """Send a link; below, the ones that still work."""
    address, status = request.form.get("email", "").strip(), 200
    if request.method == "POST" and mailing.mail_on():
        owner = get_repo().users.by_email(address) if address else None
        if owner:
            flash(f"{owner['username']} already has an account with that address. "
                  "You can change its role here.", "info")
            return redirect(url_for("panel.user", user_id=owner["id"]))
        if valid_address(address):
            _send(address)
            flash(f"The link is on its way to {address}. It works for {MINUTES} minutes.", "info")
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


def _create(found):
    """Create the admin account, tell the sender, and log the new admin in."""
    repo, name = get_repo(), request.form["username"].strip()
    user = create_user(repo.users, name, request.form["password"], found["email"])
    repo.users.verify_email(user["id"], found["email"])
    repo.admin.set_role(user["id"], "user", "admin")
    g.user = user = repo.users.by_id(user["id"])
    write_log("signed up as an admin, invited by", found["sender"])
    mailing.notify(repo.users.by_id(found["sender_id"]), "your admin link was used", [
        f"{name} has created an admin account with the link you sent to {found['email']}."],
        "If you do not know who that is, disable the account on the admin pages.")
    welcome.send(user)
    mailing.login_alert(user)  # records this browser; the first one sends nothing
    log_in(user)
    flash(f"Welcome, {name}. You are an admin now. One more step: turn on a passkey or two-factor "
          "login on this page. The admin pages open only with one of them.", "info")
    return redirect(url_for("account.security"))


@bp.route("/join/<token>", methods=["GET", "POST"])
def join(token):
    """Create an admin account with a link."""
    data = get_repo().invites
    found = data.find(mailing.hash_token(token), time.time())
    if found is None:
        return _gone()
    if request.method == "POST":
        problem = account_problem(request.form) or email_problem(found["email"])
        if problem:
            flash(problem, "error")
        elif not data.take(found["id"]):  # used in another window at the same moment
            return _gone()
        else:
            return _create(found)
    return render_template("join.html", invite=found, username=request.form.get("username", ""))
