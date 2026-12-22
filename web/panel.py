"""The admin pages: site switches, accounts, notifications and the log of what admins did.

Two roles besides the ordinary user (column ``users.role``):

* ``admin``: switches registration and logins on or off, disables and enables ordinary users,
  writes the notifications (web/notices.py).
* ``super``: all of that, also for admins, and in addition: makes and removes admins, deletes
  disabled accounts, clears learning data, locks the site and invites admins by e-mail
  (web/invites.py). Nobody can change a super user here;
  the role is given and taken with ``python -m web.admin`` (web/admin.py).

The pages need Face ID or an authenticator code at sign-in, not only the password, and an admin
also needs a confirmed e-mail address (if the site sends e-mail). A super user does not: the role
comes from the command line, and a broken mailbox must not lock the owner out. To everyone else
the pages answer "not found".
"""
import time
from datetime import datetime, timezone
from functools import wraps

from flask import (Blueprint, abort, flash, g, redirect, render_template, request, session,
                   url_for)
from werkzeug.security import check_password_hash

from web import mailing, notices, switches
from web.auth import STAFF, has_second_factor, record_attempt, throttled
from web.db import get_repo

bp = Blueprint("panel", __name__, url_prefix="/admin")
SHOWN = 100  # accounts or log lines on one page
SWITCHES = {  # name: (what the log says when on, when off, roles that may change it)
    "registration": ("opened registration", "closed registration", STAFF),
    "logins": ("switched logins on", "switched logins off", STAFF),
    "locked": ("locked the site", "unlocked the site", ("super",)),
}


# How long a notification is shown: (name, label, seconds)
HOURS = 3600
DAYS = 24 * HOURS
LIMITS = (("1h", "1 hour", HOURS), ("6h", "6 hours", 6 * HOURS), ("1d", "1 day", DAYS),
          ("3d", "3 days", 3 * DAYS), ("1w", "1 week", 7 * DAYS), ("2w", "2 weeks", 14 * DAYS),
          ("1m", "1 month", 30 * DAYS), ("3m", "3 months", 91 * DAYS),
          ("open", "Until I end it", 0))
MAX_TITLE, MAX_BODY = 80, 1000


def _unconfirmed(staff):
    """True for an admin whose e-mail address is missing or not confirmed."""
    return staff["role"] == "admin" and mailing.mail_on() and not mailing.can_mail(staff)


def staff_only(*roles):
    """Let only these roles in, and only after a sign-in with Face ID or an authenticator code."""
    def decorate(view):
        """Wrap one view."""
        @wraps(view)
        def wrapped(*args, **kwargs):
            """Check the visitor, then run the view."""
            if g.user is None:
                return redirect(url_for("auth.login", next=url_for("panel.home")))
            if g.user["role"] not in roles:
                abort(404)
            ready = has_second_factor(g.user)
            if not ready or not session.get("strong") or _unconfirmed(g.user):
                return render_template("admin_prove.html", ready=ready,
                                       unconfirmed=_unconfirmed(g.user)), 403
            return view(*args, **kwargs)
        return wrapped
    return decorate


def write_log(action, target=""):
    """Write the action down under the name of the admin who is logged in."""
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    get_repo().admin.add_log(now, g.user["username"], action, target)


def _when(value):
    """A stored time (ISO text or seconds) as '21 Dec 2026, 22:05 UTC', or '-'."""
    if not value:
        return "-"
    moment = (datetime.fromisoformat(value) if isinstance(value, str)
              else datetime.fromtimestamp(value, timezone.utc))
    return f"{moment:%d %b %Y, %H:%M} UTC"


def may_change(target):
    """True when the admin who is logged in may act on this account."""
    if target["id"] == g.user["id"] or target["role"] == "super":
        return False
    return target["role"] == "user" or g.user["role"] == "super"


def _target(user_id):
    """The account an action is about; stops with an error page if it is out of reach."""
    target = get_repo().admin.card(user_id)
    if target is None:
        abort(404, "That account does not exist any more.")
    if not may_change(target):
        abort(403, "You cannot change this account.")
    return target


def _confirmed(typed):
    """For steps that cannot be undone: the admin's own password and a typed word are right."""
    guard, key, ip_address = get_repo().guard, f"admin:{g.user['id']}", request.remote_addr or "?"
    if throttled(guard, key, ip_address):
        flash("Too many wrong passwords. Please wait 15 minutes.", "error")
        return False
    if not check_password_hash(g.user["pw_hash"], request.form.get("current", "")):
        record_attempt(guard, key, ip_address)
        flash("Your password is not right. Nothing was changed.", "error")
        return False
    if request.form.get("confirm", "").strip().lower() != typed.lower():
        flash(f'Type "{typed}" to confirm. Nothing was changed.', "error")
        return False
    return True


def _back(user_id):
    """Back to the page of one account."""
    return redirect(url_for("panel.user", user_id=user_id))


def _result(done, action, target, message):
    """Log a change that worked; say so if the account changed in the meantime."""
    if done:
        write_log(action, target["username"])
        flash(message, "info")
    else:
        flash("The account changed in the meantime. Please look again.", "error")


@bp.get("/")
@staff_only(*STAFF)
def home():
    """The switches, the number of accounts and the latest actions."""
    data = get_repo().admin
    return render_template("admin.html", counts=data.counts(), log=data.recent_log(5), when=_when)


@bp.post("/switch/<name>")
@staff_only(*STAFF)
def switch(name):
    """Turn one of the site switches on or off."""
    if name not in SWITCHES:
        abort(404)
    said_on, said_off, roles = SWITCHES[name]
    if g.user["role"] not in roles:
        abort(403, "Only a super user can do this.")
    turn_on = request.form.get("on") == "1"
    if name == "locked":
        switches.change("note", request.form.get("note", "").strip())
    switches.change(name, turn_on)
    write_log(said_on if turn_on else said_off)
    said = said_on if turn_on else said_off
    flash(f"Done: you {said}.", "info")
    return redirect(url_for("panel.home"))


@bp.get("/users")
@staff_only(*STAFF)
def users():
    """All accounts, or those whose name or address contains the search text."""
    text = request.args.get("q", "").strip()[:100]
    found = get_repo().admin.find(text, SHOWN + 1)
    return render_template("admin_users.html", rows=found[:SHOWN], more=len(found) > SHOWN,
                           text=text, when=_when)


@bp.get("/users/<int:user_id>")
@staff_only(*STAFF)
def user(user_id):
    """One account and what this admin may do with it."""
    target = get_repo().admin.card(user_id)
    if target is None:
        abort(404, "That account does not exist any more.")
    return render_template("admin_user.html", u=target, allowed=may_change(target), when=_when,
                           minutes=mailing.TTL["invite"] // 60)


@bp.post("/users/<int:user_id>/disable")
@staff_only(*STAFF)
def disable(user_id):
    """Log the account out everywhere and refuse new logins until it is enabled again."""
    target = _target(user_id)
    _result(get_repo().admin.set_disabled(user_id, target["role"], True), "disabled", target,
            f"{target['username']} is disabled and logged out everywhere.")
    return _back(user_id)


@bp.post("/users/<int:user_id>/enable")
@staff_only(*STAFF)
def enable(user_id):
    """Let the account log in again."""
    target = _target(user_id)
    _result(get_repo().admin.set_disabled(user_id, target["role"], False), "enabled", target,
            f"{target['username']} can log in again.")
    return _back(user_id)


@bp.post("/users/<int:user_id>/role")
@staff_only("super")
def role(user_id):
    """Take the admin rights away. Giving them needs a link (web/invites.py); only a site that
    cannot send e-mail does it here."""
    target = _target(user_id)
    new = "user" if target["role"] == "admin" else "admin"
    if new == "admin" and mailing.mail_on():
        abort(403, "Send an admin link for this.")
    done = get_repo().admin.set_role(user_id, target["role"], new)
    if new == "admin":
        _result(done, "made admin", target, f"{target['username']} is an admin now.")
    else:
        _result(done, "removed as admin", target, f"{target['username']} is no longer an admin.")
    return _back(user_id)


@bp.post("/users/<int:user_id>/clear")
@staff_only("super")
def clear(user_id):
    """Delete the learning data of one account and keep the account."""
    target = _target(user_id)
    if _confirmed(target["username"]):
        get_repo().admin.clear_learning(user_id)
        _result(True, "cleared the learning data of", target,
                f"The learning data of {target['username']} was deleted.")
    return _back(user_id)


@bp.post("/users/<int:user_id>/delete")
@staff_only("super")
def delete(user_id):
    """Delete a disabled account and everything stored with it."""
    target = _target(user_id)
    if not target["disabled"]:
        flash("Disable the account first.", "error")
    elif _confirmed(target["username"]):
        done = get_repo().admin.delete_disabled(user_id)
        _result(done, "deleted", target, f"The account {target['username']} was deleted.")
        if done:
            return redirect(url_for("panel.users"))
    return _back(user_id)


@bp.post("/clear-everyone")
@staff_only("super")
def clear_everyone():
    """Delete the learning data of every account, the admin's own included."""
    if _confirmed("clear everyone"):
        get_repo().admin.clear_learning()
        write_log("cleared the learning data of everyone")
        flash("The learning data of all accounts was deleted.", "info")
    return redirect(url_for("panel.home"))


# ---------- notifications ----------
def _notice_form(old=None):
    """The notification as typed into the form, or None (and a message) when it is not complete.
    ``old`` = the one being changed: its end stays unless another time was chosen."""
    form, now = request.form, time.time()
    title, body = form.get("title", "").strip(), form.get("body", "").strip()
    body = "\n".join(body.splitlines())  # browsers send \r\n
    seconds = {name: length for name, _label, length in LIMITS}.get(form.get("limit", ""))
    if not title or len(title) > MAX_TITLE or len(body) > MAX_BODY:
        flash(f"A notification needs a title (up to {MAX_TITLE} characters) and a text of up to "
              f"{MAX_BODY} characters.", "error")
        return None
    if seconds is None:
        ends = old["ends"] if old else now + 7 * DAYS
    else:
        ends = now + seconds if seconds else 0
    kind = form.get("kind", "")
    return {"title": title, "body": body, "ends": ends, "created": now,
            "kind": kind if kind in dict(notices.KINDS) else notices.KINDS[0][0]}


def _notice(notice_id):
    """The stored notification; stops with an error page if it is gone."""
    found = get_repo().notices.get(notice_id)
    if found is None:
        abort(404, "That notification does not exist any more.")
    return found


def _notice_done(action, title, message):
    """After a change: use it at once, write it down, back to the list."""
    switches.forget()
    write_log(action, title)
    flash(message, "info")
    return redirect(url_for("panel.notifications"))


@bp.route("/notifications", methods=["GET", "POST"])
@staff_only(*STAFF)
def notifications():
    """Write a notification for all users; below, the ones there are."""
    if request.method == "POST":
        new = _notice_form()
        if new:
            get_repo().notices.add(new)
            return _notice_done("sent the notification", new["title"],
                                "The notification is on the site now.")
    rows = get_repo().notices.latest(SHOWN)
    seen, accounts = notices.read_counts(rows)
    return render_template("admin_notices.html", rows=rows, seen=seen, accounts=accounts,
                           now=time.time(), form=request.form, limits=LIMITS,
                           kinds=notices.KINDS), 400 if request.method == "POST" else 200


@bp.route("/notifications/<int:notice_id>", methods=["GET", "POST"])
@staff_only(*STAFF)
def notification(notice_id):
    """Change the text, the kind or the end of one notification."""
    old = _notice(notice_id)
    if request.method == "POST":
        new = _notice_form(old)
        if new:
            get_repo().notices.change(notice_id, new)
            return _notice_done("changed the notification", new["title"], "Saved.")
    return render_template("admin_notice.html", old=old, form=request.form or old, limits=LIMITS,
                           kinds=notices.KINDS, now=time.time())


@bp.post("/notifications/<int:notice_id>/end")
@staff_only(*STAFF)
def end_notification(notice_id):
    """Stop showing it now; the admins still see it in their list."""
    old = _notice(notice_id)
    get_repo().notices.change(notice_id, {**dict(old), "ends": time.time()})
    return _notice_done("ended the notification", old["title"], "Nobody sees it any more.")


@bp.post("/notifications/<int:notice_id>/delete")
@staff_only(*STAFF)
def delete_notification(notice_id):
    """Remove it for everyone, also from this list."""
    old = _notice(notice_id)
    get_repo().notices.delete(notice_id)
    return _notice_done("deleted the notification", old["title"], "The notification is deleted.")


@bp.get("/log")
@staff_only(*STAFF)
def log():
    """What admins did, newest first."""
    return render_template("admin_log.html", log=get_repo().admin.recent_log(SHOWN), when=_when)
