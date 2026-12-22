"""The settings of an account: profile and e-mail, sign-in, and the user's data.

Everything that asks for a password has a page of its own. So the settings pages themselves have no
password box, and phones and password managers do not offer to fill one in as they open. The
Accessibility tab is web/access.py, because it also works without an account.
"""
import json
from datetime import datetime

from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

from web import mailing, store
from web.auth import (email_problem, hash_password, log_in, login_required, password_problem,
                      record_attempt, throttled)
from web.db import get_repo

bp = Blueprint("account", __name__, url_prefix="/account")


@bp.get("/")
@login_required
def page():
    """The first settings tab: name, e-mail address and login alerts."""
    return render_template("account.html")


@bp.get("/security")
@login_required
def security():
    """Sign-in and security: password, Face ID and two-factor login."""
    return render_template("security.html", passkeys=get_repo().passkeys.for_user(g.user["id"]),
                           by_mail=mailing.can_mail(g.user))


@bp.post("/theme")
@login_required
def theme():
    """Switch between the light and the dark look."""
    new = "dark" if g.user["theme"] != "dark" else "light"
    get_repo().users.set_theme(g.user["id"], new)
    return redirect(request.referrer or url_for("account.page"))


@bp.post("/alerts")
@login_required
def alerts():
    """Switch the e-mail about logins from new browsers on or off."""
    get_repo().users.set_switch(g.user["id"], "login_alerts", not g.user["login_alerts"])
    return redirect(url_for("account.page"))


@bp.post("/mix")
@login_required
def mix():
    """Switch vocabulary in the daily mix on or off."""
    get_repo().users.set_switch(g.user["id"], "mix_vocab", not g.user["mix_vocab"])
    return redirect(url_for("account.page"))


@bp.post("/speak")
@login_required
def speak():
    """Switch reading every answer aloud on or off (the speaker button is always there)."""
    get_repo().users.set_switch(g.user["id"], "speak_auto", not g.user["speak_auto"])
    return redirect(url_for("account.page"))


@bp.route("/password", methods=["GET", "POST"])
@login_required
def password():
    """Change the password (needs the current one); other devices are logged out."""
    if request.method == "GET":
        return render_template("account_password.html")
    form = request.form
    problem = password_problem(g.user["username"], form.get("new", ""))
    if not check_password_hash(g.user["pw_hash"], form.get("current", "")):
        flash("The current password is not right.", "error")
    elif form.get("new", "") != form.get("confirm", ""):
        flash("The two new passwords differ.", "error")
    elif problem:
        flash(problem, "error")
    else:
        users = get_repo().users
        users.set_password(g.user["id"], hash_password(form["new"]))
        user = users.by_id(g.user["id"])
        log_in(user, session.get("strong", False))
        mailing.notify(user, "your password was changed", ["The password of your account was "
                                                           "just changed."])
        flash("Password changed. Other devices were logged out.", "info")
        return redirect(url_for("account.security"))
    return redirect(url_for("account.password"))


@bp.route("/email", methods=["GET", "POST"])
@login_required
def email():
    """Set, change or remove the e-mail address (needs the password; must be confirmed again)."""
    if request.method == "GET":
        return render_template("account_email.html")
    new = request.form.get("email", "").strip()
    problem = email_problem(new, g.user["id"])
    if not check_password_hash(g.user["pw_hash"], request.form.get("current", "")):
        problem = "The password is not right."
    if problem:
        flash(problem, "error")
        return redirect(url_for("account.email"))
    if new.lower() != (g.user["email"] or "").lower():
        users = get_repo().users
        users.set_email(g.user["id"], new, verified=False)
        mailing.notify(g.user, "your e-mail address was changed", [
            "The e-mail address of your account was changed. This message goes to the old "
            "address; the new one has to be confirmed before it can be used."])
        mailing.send_verification(users.by_id(g.user["id"]))
        flash("Saved. Open the link we e-mailed to confirm the new address." if new
              and mailing.mail_on() else "Saved.", "info")
    return redirect(url_for("account.page"))


@bp.post("/email/resend")
@login_required
def resend():
    """Send the confirmation link again (at most three times per 15 minutes)."""
    guard, key = get_repo().guard, f"verify:{g.user['id']}"
    if g.user["email"] and not g.user["email_verified"]:
        if throttled(guard, key, request.remote_addr or "?", (3, 30)):
            flash("Please wait a few minutes before asking again.", "error")
        else:
            record_attempt(guard, key, request.remote_addr or "?")
            mailing.send_verification(g.user)
            flash("We sent the link again.", "info")
    return redirect(url_for("account.page"))


@bp.get("/data")
@login_required
def your_data():
    """Download or delete what the site stores about the user."""
    return render_template("account_data.html")


@bp.get("/export")
@login_required
def export():
    """Download everything the site stores about the user as JSON."""
    history = store.UserHistory(get_repo().learning, g.user["id"])
    payload = {
        "username": g.user["username"], "email": g.user["email"], "created": g.user["created"],
        "exported": datetime.now().isoformat(timespec="seconds"), "runs": history.data,
    }
    body = json.dumps(payload, ensure_ascii=False, indent=1)
    return body, 200, {"Content-Type": "application/json; charset=utf-8",
                       "Content-Disposition": 'attachment; filename="case-trainer-data.json"'}


@bp.post("/clear-history")
@login_required
def clear_history():
    """Delete the learning history but keep the account."""
    if request.form.get("confirm", "").strip().lower() == "clear":
        store.UserHistory(get_repo().learning, g.user["id"]).clear()
        flash("History deleted.", "info")
    else:
        flash('Type "clear" to confirm.', "error")
    return redirect(url_for("account.your_data"))


@bp.route("/delete", methods=["GET", "POST"])
@login_required
def delete():
    """Delete the account and everything stored with it."""
    if request.method == "GET":
        return render_template("account_delete.html")
    if not check_password_hash(g.user["pw_hash"], request.form.get("current", "")):
        flash("The password is not right, nothing was deleted.", "error")
        return redirect(url_for("account.delete"))
    get_repo().users.delete(g.user["id"])
    session.clear()
    flash("Your account and all its data were deleted.", "info")
    return redirect(url_for("auth.login"))
