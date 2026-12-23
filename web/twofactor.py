"""Two-factor login with an authenticator app (TOTP) and one-time recovery codes.

The second step of the login also takes the code that is e-mailed when Face ID is on and somebody
logs in with the password instead (``auth.second_step``).
"""
import hashlib
import hmac
import json
import secrets
import time

from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

from web import auth, mailing, qr, totp
from web.db import get_repo

bp = Blueprint("twofactor", __name__)
PENDING_SECONDS = {"app": 5 * 60, "mail": mailing.TTL["login"]}  # from the password to the code
RECOVERY_CODES = 8
ONE_AT_A_TIME = "Turn the passkey off first. Only one of the two can be on."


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


def _check(user, code, how="app"):
    """Throttled check of an app (or recovery) code, or an e-mailed one: 'ok', 'wrong', 'locked'."""
    guard, key = get_repo().guard, f"2fa:{user['id']}"
    ip_address = request.remote_addr or "?"
    if auth.throttled(guard, key, ip_address):
        return "locked"
    if how == "mail":
        kind = "mail" if mailing.accept_login_code(user, code) else None
    else:
        kind = accept_code(user, code)
    if kind is None:
        auth.record_attempt(guard, key, ip_address)
        return "wrong"
    if kind == "recovery":
        mailing.notify(user, "a recovery code was used", [
            "A one-time recovery code was just used to log in to your account."])
    return "ok"


def _pending():
    """(login that waits for its code, its user), or (None, None) if it has to start again."""
    pending = session.get("pending") or {}
    problem, user = "The login timed out. Please start again.", None
    if pending and time.time() - pending["ts"] <= PENDING_SECONDS[pending.get("how", "app")]:
        user = get_repo().users.by_id(pending["uid"])
        problem = auth.refusal(user) if user else "Please log in again."
    if problem:  # too late, or disabled, deleted or locked out since the password was checked
        session.pop("pending", None)
        flash(problem, "error")
        return None, None
    return pending, user


def _masked(address):
    """An address for somebody who only knows the password: 'j…@example.org'."""
    return f"{address[:1]}…@{address.rsplit('@', 1)[-1]}"


@bp.route("/login/2fa", methods=["GET", "POST"])
def login_step():
    """Second step of the login: a code from the authenticator app, or an e-mailed one.

    An e-mailed code does not open the admin pages (``strong``): whoever reads the mailbox could
    reset the password as well, so it would not prove more than that.
    """
    pending, user = _pending()
    if pending is None:
        return redirect(url_for("auth.login"))
    how, status = pending.get("how", "app"), 200
    if request.method == "POST":
        result = _check(user, request.form.get("code", ""), how)
        if result == "ok":
            return auth.finish_login(user, pending["next"], strong=how == "app")
        status = 429 if result == "locked" else 200
        flash("Too many wrong codes. Please wait 15 minutes." if result == "locked"
              else "That code is not right.", "error")
    sent_to = _masked(user["email"]) if how == "mail" else ""
    return render_template("twofactor_login.html", sent_to=sent_to), status


@bp.post("/login/2fa/resend")
def resend():
    """E-mail a new code; the one before stops working."""
    pending, user = _pending()
    if pending is None:
        return redirect(url_for("auth.login"))
    if pending.get("how") == "mail":
        if auth.mail_code(user):
            session["pending"] = {**pending, "ts": time.time()}
            flash("We sent a new code. The old one no longer works.", "info")
        else:
            flash("We already sent several codes. Please wait 15 minutes.", "error")
    return redirect(url_for("twofactor.login_step"))


def _face_id_is_on():
    """True while two-factor login cannot be switched on, because Face ID is in use."""
    return not g.user["totp_enabled"] and bool(get_repo().passkeys.for_user(g.user["id"]))


@bp.get("/account/2fa")
@auth.login_required
def page():
    """Status, set-up and switch-off of two-factor login."""
    if _face_id_is_on():
        return redirect(url_for("account.security"))
    secret = g.user["totp_secret"]
    pending = bool(secret) and not g.user["totp_enabled"]
    if not pending:
        return render_template("twofactor.html", pending=False)
    link = totp.uri(secret, g.user["username"], "Case Trainer")
    return render_template("twofactor.html", pending=True, spaced=totp.spaced(secret), link=link,
                           code=qr.drawing(link))


@bp.post("/account/2fa/start")
@auth.login_required
def start():
    """Create a secret to add to the authenticator app (not active until a code is confirmed)."""
    problem = (auth.PROVE_FIRST if auth.must_prove(g.user)
               else ONE_AT_A_TIME if _face_id_is_on() else None)
    if problem:
        flash(problem, "error")
        return redirect(url_for("account.security"))
    if not g.user["totp_enabled"]:
        get_repo().users.set_totp(g.user["id"], totp.new_secret(), False)
    return redirect(url_for("twofactor.page"))


@bp.post("/account/2fa/enable")
@auth.login_required
def enable():
    """Switch two-factor login on once the app shows a correct code; show recovery codes."""
    user, users = g.user, get_repo().users
    if not user["totp_secret"] or user["totp_enabled"] or _face_id_is_on():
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
        return redirect(url_for("account.security"))
    flash("Too many wrong codes. Please wait." if result == "locked"
          else "That code is not right.", "error")
    return redirect(url_for("twofactor.page"))
