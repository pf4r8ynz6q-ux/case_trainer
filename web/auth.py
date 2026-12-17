"""Accounts: registration, login with lockout, logout."""
import hashlib
import re
import time
from datetime import datetime, timezone
from functools import wraps
from urllib.parse import urlsplit

from flask import (Blueprint, current_app, flash, g, redirect, render_template, request,
                   session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

from web.db import get_db

bp = Blueprint("auth", __name__)

USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,30}$")
MIN_PASSWORD, MAX_PASSWORD = 10, 128
WINDOW_SECONDS = 15 * 60
MAX_FAILS_PER_USER = 5
MAX_FAILS_PER_IP = 30
# Checked when the user does not exist, so a wrong name and a wrong password take equally long
DUMMY_HASH = generate_password_hash("no-such-user-password")


def hash_password(password):
    """Salted scrypt hash of a password."""
    return generate_password_hash(password)


def session_version(pw_hash):
    """Short fingerprint of the password hash; changing the password logs other devices out."""
    return hashlib.sha256(pw_hash.encode()).hexdigest()[:16]


def password_problem(username, password):
    """Why a new password is not acceptable, or None."""
    if len(password) < MIN_PASSWORD:
        return f"Use at least {MIN_PASSWORD} characters (a few words in a row is fine)."
    if len(password) > MAX_PASSWORD:
        return f"Use at most {MAX_PASSWORD} characters."
    if password.lower() == username.lower():
        return "The password must not be your username."
    return None


def create_user(db, username, password):
    """Insert a user and return the row; the caller has validated both values."""
    db.execute(
        "INSERT INTO users (username, pw_hash, created) VALUES (?, ?, ?)",
        (username, hash_password(password), datetime.now(timezone.utc).isoformat()),
    )
    db.commit()
    return db.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()


def too_many_failures(db, username, ip_address):
    """True when this name or this address failed to log in too often lately."""
    since = time.time() - WINDOW_SECONDS
    by_name = db.execute("SELECT COUNT(*) FROM login_attempts WHERE username = ? AND ts > ?",
                         (username.lower(), since)).fetchone()[0]
    by_ip = db.execute("SELECT COUNT(*) FROM login_attempts WHERE ip = ? AND ts > ?",
                       (ip_address, since)).fetchone()[0]
    return by_name >= MAX_FAILS_PER_USER or by_ip >= MAX_FAILS_PER_IP


def record_failure(db, username, ip_address):
    """Remember a failed login (and drop records older than the window)."""
    now = time.time()
    db.execute("DELETE FROM login_attempts WHERE ts < ?", (now - WINDOW_SECONDS,))
    db.execute("INSERT INTO login_attempts (username, ip, ts) VALUES (?, ?, ?)",
               (username.lower(), ip_address, now))
    db.commit()


def safe_next(target):
    """Only follow a 'next' address that stays on this site."""
    parts = urlsplit(target or "")
    if parts.scheme or parts.netloc or not (target or "").startswith("/") \
            or (target or "").startswith("//"):
        return url_for("quiz.menu")
    return target


def log_in(user):
    """Start a fresh session for a user (a new session id and CSRF token every time)."""
    session.clear()
    session["uid"] = user["id"]
    session["sv"] = session_version(user["pw_hash"])
    session.permanent = True


def load_user():
    """before_request: put the logged-in user (or None) on ``g``."""
    g.user = None
    uid = session.get("uid")
    if uid is None:
        return
    row = get_db().execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
    if row is None or session.get("sv") != session_version(row["pw_hash"]):
        session.clear()
        return
    g.user = row


def login_required(view):
    """Redirect visitors who are not logged in to the login page."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        """Run the view only for logged-in users."""
        if g.user is None:
            return redirect(url_for("auth.login", next=request.full_path.rstrip("?")))
        return view(*args, **kwargs)
    return wrapped


@bp.route("/register", methods=["GET", "POST"])
def register():
    """Create an account (with an invite code if the site asks for one)."""
    config = current_app.config
    if config["REGISTRATION"] == "closed":
        return render_template("message.html", title="Registration is closed",
                               text="Ask the site owner for an account."), 403
    if request.method == "POST":
        error = _registration_error(request.form)
        if error is None:
            user = create_user(get_db(), request.form["username"].strip(),
                               request.form["password"])
            log_in(user)
            return redirect(url_for("quiz.menu"))
        flash(error, "error")
    return render_template("register.html", needs_code=bool(config["INVITE_CODE"]))


def _registration_error(form):
    """What is wrong with a registration form, or None when the account can be made."""
    config = current_app.config
    username, password = form.get("username", "").strip(), form.get("password", "")
    if config["INVITE_CODE"] and form.get("invite", "").strip() != config["INVITE_CODE"]:
        return "That invite code is not right."
    if not USERNAME_RE.match(username):
        return "Usernames have 3-30 letters, digits, dots, dashes or underscores."
    if password != form.get("confirm", ""):
        return "The two passwords differ."
    problem = password_problem(username, password)
    if problem:
        return problem
    taken = get_db().execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone()
    return "That username is taken." if taken else None


@bp.route("/login", methods=["GET", "POST"])
def login():
    """Log in; repeated failures lock the name and the address for a while."""
    if request.method == "POST":
        db = get_db()
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        ip_address = request.remote_addr or "?"
        if too_many_failures(db, username, ip_address):
            flash("Too many failed attempts. Please wait 15 minutes and try again.", "error")
            return render_template("login.html"), 429
        user = db.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        valid = check_password_hash(user["pw_hash"] if user else DUMMY_HASH, password)
        if user and valid:
            log_in(user)
            return redirect(safe_next(request.args.get("next")))
        record_failure(db, username, ip_address)
        flash("Wrong username or password.", "error")
    return render_template("login.html")


@bp.post("/logout")
def logout():
    """End the session."""
    session.clear()
    return redirect(url_for("auth.login"))
