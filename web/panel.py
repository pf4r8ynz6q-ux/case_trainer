"""The admin pages: site switches, accounts and the log of what admins did.

Two roles besides the ordinary user (column ``users.role``):

* ``admin``: switches registration and logins on or off, disables and enables ordinary users.
* ``super``: all of that, also for admins, and in addition: makes and removes admins, deletes
  disabled accounts, clears learning data and locks the site. Nobody can change a super user here;
  the role is given and taken with ``python -m web.admin`` (web/admin.py).

The pages need Face ID or an authenticator code at sign-in, not only the password. To everyone
else they answer "not found".
"""
from datetime import datetime, timezone
from functools import wraps

from flask import (Blueprint, abort, flash, g, redirect, render_template, request, session,
                   url_for)
from werkzeug.security import check_password_hash

from web import switches
from web.auth import STAFF, has_second_factor, record_attempt, throttled
from web.db import get_repo

bp = Blueprint("panel", __name__, url_prefix="/admin")
SHOWN = 100  # accounts or log lines on one page
SWITCHES = {  # name: (what the log says when on, when off, roles that may change it)
    "registration": ("opened registration", "closed registration", STAFF),
    "logins": ("switched logins on", "switched logins off", STAFF),
    "locked": ("locked the site", "unlocked the site", ("super",)),
}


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
            if not ready or not session.get("strong"):
                return render_template("admin_prove.html", ready=ready), 403
            return view(*args, **kwargs)
        return wrapped
    return decorate


def _log(action, target=""):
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
        _log(action, target["username"])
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
    _log(said_on if turn_on else said_off)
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
    return render_template("admin_user.html", u=target, allowed=may_change(target), when=_when)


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
    """Make a user an admin, or take the admin rights away again."""
    target = _target(user_id)
    new = "user" if target["role"] == "admin" else "admin"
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
        _log("cleared the learning data of everyone")
        flash("The learning data of all accounts was deleted.", "info")
    return redirect(url_for("panel.home"))


@bp.get("/log")
@staff_only(*STAFF)
def log():
    """What admins did, newest first."""
    return render_template("admin_log.html", log=get_repo().admin.recent_log(SHOWN), when=_when)
