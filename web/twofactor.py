"""Two-factor login with an authenticator app (TOTP) and one-time recovery codes."""
import hashlib
import hmac
import json
import secrets
import time

from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

from web import auth, mailing, totp
from web.db import get_repo

bp = Blueprint("twofactor", __name__)
PENDING_SECONDS = 5 * 60  # time allowed between the password and the code
RECOVERY_CODES = 8


def _hash(code):
    """Recovery codes are stored hashed, ignoring case, spaces and dashes."""
    clean = "".join(ch for ch in code.lower() if ch.isalnum())
    return hashlib.sha256(clean.encode()).hexdigest()


def new_recovery_codes():
    """Eight random codes: (the readable ones to show once, their hashes to store)."""
    codes = [secrets.token_hex(5) for _ in range(RECOVERY_CODES)]
    shown = [f"{code[:5]}-{code[5:]}" for code in codes]
    return shown, [_hash(code) for code in codes]


def accept_code(user, code):
    """'totp' or 'recovery' when the code is good (and is used up), else None."""
    users = get_repo().users
    counter = totp.check(user["totp_secret"] or "", code, user["totp_last"])
    if counter is not None:
        users.accept_totp(user["id"], counter)
        return "totp"
    stored, given = json.loads(user["recovery"]), _hash(code)
    for candidate in stored:
        if hmac.compare_digest(candidate, given):
            users.set_recovery(user["id"], [h for h in stored if h != candidate])
            return "recovery"
    return None


def _check(user, code):
    """Throttled code check: 'ok', 'wrong' or 'locked'."""
    guard, key = get_repo().guard, f"2fa:{user['id']}"
    ip_address = request.remote_addr or "?"
    if auth.throttled(guard, key, ip_address):
        return "locked"
    kind = accept_code(user, code)
    if kind is None:
        auth.record_attempt(guard, key, ip_address)
        return "wrong"
    if kind == "recovery":
        mailing.notify(user, "a recovery code was used", [
            "A one-time recovery code was just used to log in to your account."])
    return "ok"


@bp.route("/login/2fa", methods=["GET", "POST"])
def login_step():
    """Second step of the login: the code from the authenticator app (or a recovery code)."""
    pending = session.get("pending")
    if not pending or time.time() - pending["ts"] > PENDING_SECONDS:
        session.pop("pending", None)
        flash("The login timed out. Please start again.", "error")
        return redirect(url_for("auth.login"))
    user = get_repo().users.by_id(pending["uid"])
    problem = auth.refusal(user) if user else "Please log in again."
    if problem:  # disabled, deleted or locked out since the password was checked
        session.pop("pending", None)
        flash(problem, "error")
        return redirect(url_for("auth.login"))
    if request.method == "POST":
        result = _check(user, request.form.get("code", ""))
        if result == "ok":
            return auth.finish_login(user, pending["next"], strong=True)
        if result == "locked":
            flash("Too many wrong codes. Please wait 15 minutes.", "error")
            return render_template("twofactor_login.html"), 429
        flash("That code is not right.", "error")
    return render_template("twofactor_login.html")


@bp.get("/account/2fa")
@auth.login_required
def page():
    """Status, set-up and switch-off of two-factor login."""
    secret = g.user["totp_secret"]
    pending = bool(secret) and not g.user["totp_enabled"]
    return render_template(
        "twofactor.html", pending=pending, spaced=totp.spaced(secret) if pending else "",
        link=totp.uri(secret, g.user["username"], "Case Trainer") if pending else "")


@bp.post("/account/2fa/start")
@auth.login_required
def start():
    """Create a secret to add to the authenticator app (not active until a code is confirmed)."""
    if auth.must_prove(g.user):
        flash(auth.PROVE_FIRST, "error")
    elif not g.user["totp_enabled"]:
        get_repo().users.set_totp(g.user["id"], totp.new_secret(), False)
    return redirect(url_for("twofactor.page"))


@bp.post("/account/2fa/enable")
@auth.login_required
def enable():
    """Switch two-factor login on once the app shows a correct code; show recovery codes."""
    user, users = g.user, get_repo().users
    if not user["totp_secret"] or user["totp_enabled"] or auth.must_prove(user):
        return redirect(url_for("twofactor.page"))
    counter = totp.check(user["totp_secret"], request.form.get("code", ""), 0)
    if counter is None:
        flash("That code is not right. Check the time on your phone and try the next one.",
              "error")
        return redirect(url_for("twofactor.page"))
    shown, hashes = new_recovery_codes()
    users.set_totp(user["id"], user["totp_secret"], True)
    users.accept_totp(user["id"], counter)
    users.set_recovery(user["id"], hashes)
    session["strong"] = True  # the code was just checked
    mailing.notify(user, "two-factor login was switched on", [
        "Logging in now needs a code from your authenticator app."])
    return render_template("twofactor_codes.html", codes=shown)


@bp.post("/account/2fa/disable")
@auth.login_required
def disable():
    """Switch two-factor login off (needs the password and a current or recovery code)."""
    user = g.user
    if not check_password_hash(user["pw_hash"], request.form.get("current", "")):
        flash("The password is not right.", "error")
        return redirect(url_for("twofactor.page"))
    result = _check(user, request.form.get("code", ""))
    if result == "ok":
        get_repo().users.set_totp(user["id"], None, False)
        mailing.notify(user, "two-factor login was switched off", [
            "Logging in no longer needs a code from an authenticator app."])
        flash("Two-factor login is off.", "info")
    else:
        flash("Too many wrong codes. Please wait." if result == "locked"
              else "That code is not right.", "error")
    return redirect(url_for("twofactor.page"))
