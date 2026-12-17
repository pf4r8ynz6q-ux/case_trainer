"""Account page: password, theme, data export and deletion."""
import json
from datetime import datetime

from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

from web import store
from web.auth import hash_password, log_in, login_required, password_problem
from web.db import get_db

bp = Blueprint("account", __name__, url_prefix="/account")


@bp.get("/")
@login_required
def page():
    """Show the account forms."""
    return render_template("account.html")


@bp.post("/theme")
@login_required
def theme():
    """Switch between the light and the dark look."""
    new = "dark" if g.user["theme"] != "dark" else "light"
    get_db().execute("UPDATE users SET theme = ? WHERE id = ?", (new, g.user["id"]))
    get_db().commit()
    return redirect(request.referrer or url_for("account.page"))


@bp.post("/password")
@login_required
def password():
    """Change the password (needs the current one); other devices are logged out."""
    form = request.form
    if not check_password_hash(g.user["pw_hash"], form.get("current", "")):
        flash("The current password is not right.", "error")
    elif form.get("new", "") != form.get("confirm", ""):
        flash("The two new passwords differ.", "error")
    elif password_problem(g.user["username"], form.get("new", "")):
        flash(password_problem(g.user["username"], form["new"]), "error")
    else:
        get_db().execute("UPDATE users SET pw_hash = ? WHERE id = ?",
                         (hash_password(form["new"]), g.user["id"]))
        get_db().commit()
        user = get_db().execute("SELECT * FROM users WHERE id = ?", (g.user["id"],)).fetchone()
        log_in(user)
        flash("Password changed.", "info")
    return redirect(url_for("account.page"))


@bp.get("/export")
@login_required
def export():
    """Download everything the site stores about the user as JSON."""
    history = store.UserHistory(get_db(), g.user["id"])
    payload = {
        "username": g.user["username"], "created": g.user["created"],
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
        store.UserHistory(get_db(), g.user["id"]).clear()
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
    get_db().execute("DELETE FROM users WHERE id = ?", (g.user["id"],))
    get_db().commit()
    session.clear()
    flash("Your account and all its data were deleted.", "info")
    return redirect(url_for("auth.login"))
