"""Password reset and e-mail confirmation through single-use links."""
import logging
import time

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from web import mailing, turnstile, welcome
from web.auth import hash_password, password_problem, record_attempt, throttled
from web.db import get_repo

bp = Blueprint("recover", __name__)
log = logging.getLogger("case_trainer.mail")
RESET_LIMITS = (3, 10)  # reset requests per address and per visitor in 15 minutes
GONE = ("This link is no longer valid", "It has expired or was already used. Links work "
        "only once, and only for a limited time.")


def _gone():
    """The page for a link that is expired, used or never existed."""
    return render_template("message.html", title=GONE[0], text=GONE[1]), 400


def _request_reset(address):
    """Send a reset link if the address belongs to an account whose e-mail is confirmed."""
    guard, ip_address = get_repo().guard, request.remote_addr or "?"
    key = f"reset:{address[:254]}"
    if throttled(guard, key, ip_address, RESET_LIMITS):
        log.info("reset request: too many requests, nothing sent")
        return
    record_attempt(guard, key, ip_address)
    user = get_repo().users.by_email(address)
    if user and user["email_verified"] and not user["disabled"]:
        mailing.send_reset(user)
    else:
        log.info("reset request: %s, nothing sent",
                 "not confirmed or disabled" if user else "no account with that address")


@bp.route("/forgot", methods=["GET", "POST"])
def forgot():
    """Ask for a reset link. The answer is the same whether or not the address is known."""
    if not mailing.mail_on():
        abort(404)
    if request.method == "POST":
        if not turnstile.passed():
            flash(turnstile.message(), "error")
            return render_template("forgot.html"), 400
        _request_reset(request.form.get("email", "").strip())
        flash("If that address belongs to an account with a confirmed e-mail, a reset link "
              "is on its way. It works for 30 minutes.", "info")
        return redirect(url_for("auth.login"))
    return render_template("forgot.html")


def _valid_reset(token):
    """The (token record, user) behind a reset link, or (None, None)."""
    found = get_repo().guard.peek_token("reset", mailing.hash_token(token), time.time())
    user = get_repo().users.by_id(found.user_id) if found else None
    if user is None or user["disabled"] or (user["email"] or "").lower() != found.data:
        return None, None  # disabled, or the address changed after the link was sent
    return found, user


@bp.route("/reset/<token>", methods=["GET", "POST"])
def reset(token):
    """Choose a new password with a reset link."""
    found, user = _valid_reset(token) if mailing.mail_on() else (None, None)
    if found is None:
        return _gone()
    if request.method == "POST":
        new = request.form.get("new", "")
        problem = password_problem(user["username"], new)
        if new != request.form.get("confirm", ""):
            flash("The two passwords differ.", "error")
        elif problem:
            flash(problem, "error")
        elif get_repo().guard.take_token("reset", found.token_hash, time.time()) is None:
            return _gone()
        else:
            get_repo().users.set_password(user["id"], hash_password(new))
            get_repo().users.verify_email(user["id"], found.data)
            mailing.notify(user, "your password was changed", [
                "The password of your account was just changed with a reset link."])
            flash("Password changed. Log in with the new one.", "info")
            return redirect(url_for("auth.login"))
    return render_template("reset.html", token=token)


@bp.get("/verify/<token>")
def verify(token):
    """Confirm an e-mail address with the link sent to it."""
    found = get_repo().guard.take_token("verify", mailing.hash_token(token), time.time())
    user = get_repo().users.by_id(found.user_id) if found else None
    if user is None or (user["email"] or "").lower() != found.data:
        return _gone()
    get_repo().users.verify_email(user["id"], found.data)
    text = "Thank you. You can now reset your password by e-mail and receive login alerts."
    if welcome.send(user):
        text += " We have just sent you a short introduction to the app."
    return render_template("message.html", title="E-mail address confirmed", text=text)
