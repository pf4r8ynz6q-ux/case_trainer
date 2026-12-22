"""Account pages: profile and e-mail, the sign-in and security page, data and deletion."""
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
    """Show the account forms."""
    return render_template("account.html")


@bp.get("/security")
@login_required
def security():
    """Sign-in and security: password, Face ID and two-factor login."""
    return render_template("security.html", passkeys=get_repo().passkeys.for_user(g.user["id"]))


@bp.post("/theme")
@login_required
def theme():
    """Switch between the light and the dark look."""
    new = "dark" if g.user["theme"] != "dark" else "light"
    get_repo().users.set_theme(g.user["id"], new)
    return redirect(request.referrer or url_for("account.page"))


@bp.post("/colorblind")
@login_required
def colorblind():
    """Switch the colorblind-friendly colours (blue / orange, with ✓ and ✗) on or off."""
    get_repo().users.set_colorblind(g.user["id"], not g.user["colorblind"])
    return redirect(url_for("account.page"))


@bp.post("/alerts")
@login_required
def alerts():
    """Switch the e-mail about logins from new browsers on or off."""
    get_repo().users.set_alerts(g.user["id"], not g.user["login_alerts"])
    return redirect(url_for("account.page"))


@bp.post("/password")
@login_required
def password():
    """Change the password (needs the current one); other devices are logged out."""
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
        flash("Password changed.", "info")
    return redirect(url_for("account.security"))


@bp.post("/email")
@login_required
def email():
    """Set, change or remove the e-mail address (needs the password; must be confirmed again)."""
    new = request.form.get("email", "").strip()
    problem = email_problem(new, g.user["id"])
    if not check_password_hash(g.user["pw_hash"], request.form.get("current", "")):
        flash("The password is not right.", "error")
    elif problem:
        flash(problem, "error")
    elif new.lower() != (g.user["email"] or "").lower():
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
    return redirect(url_for("account.page"))


@bp.post("/delete")
@login_required
def delete():
    """Delete the account and everything stored with it."""
    if not check_password_hash(g.user["pw_hash"], request.form.get("current", "")):
        flash("The password is not right, nothing was deleted.", "error")
        return redirect(url_for("account.page"))
    get_repo().users.delete(g.user["id"])
    session.clear()
    flash("Your account and all its data were deleted.", "info")
    return redirect(url_for("auth.login"))
