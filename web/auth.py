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

from web import mailing, switches, turnstile
from web.db import get_repo
from web.mailer import valid_address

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


def create_user(users, username, password, email=None):
    """Insert a user and return the row; the caller has validated the values."""
    return users.create(username, hash_password(password),
                        datetime.now(timezone.utc).isoformat(), email)


def throttled(guard, key, ip_address, limits=(MAX_FAILS_PER_USER, MAX_FAILS_PER_IP)):
    """True when this key (a name, or 'reset:..', '2fa:..') or address tried too often lately."""
    by_key, by_ip = guard.count_attempts(key, ip_address, time.time() - WINDOW_SECONDS)
    return by_key >= limits[0] or by_ip >= limits[1]


def record_attempt(guard, key, ip_address):
    """Remember an attempt (and drop records older than the window)."""
    now = time.time()
    guard.add_attempt(key, ip_address, now, now - WINDOW_SECONDS)


def safe_next(target):
    """Only follow a 'next' address that stays on this site."""
    parts = urlsplit(target or "")
    if parts.scheme or parts.netloc or not (target or "").startswith("/") \
            or (target or "").startswith("//"):
        return url_for("quiz.menu")
    return target


STAFF = ("admin", "super")


def refusal(user):
    """Why this account may not log in right now, or None. Said only after a right password."""
    now = switches.current()
    if user["disabled"]:
        return "This account is disabled. Please contact the site owner."
    if now["locked"] and user["role"] != "super":
        return "The site is closed for maintenance. Please try again later."
    if not now["logins"] and user["role"] not in STAFF:
        return "Logging in is switched off at the moment. Please try again later."
    return None


def has_second_factor(user):
    """True when the account has an authenticator app or a Face ID device."""
    return bool(user["totp_enabled"]) or bool(get_repo().passkeys.for_user(user["id"]))


def second_step(user):
    """What a login with the password needs as well: 'app', 'mail' or None.

    An authenticator app asks for its code. With Face ID on, the password alone would be a way
    around it, so a code goes to the confirmed e-mail address. Without such an address the
    password has to be enough: otherwise a device without Face ID would lock its user out.
    """
    if user["totp_enabled"]:
        return "app"
    if mailing.can_mail(user) and get_repo().passkeys.for_user(user["id"]):
        return "mail"
    return None


def mail_code(user):
    """Send a login code, but not again and again; False if there were too many already."""
    guard, key, ip_address = get_repo().guard, f"code:{user['id']}", request.remote_addr or "?"
    if throttled(guard, key, ip_address):
        return False
    record_attempt(guard, key, ip_address)
    mailing.send_login_code(user)
    return True


def must_prove(user):
    """True for an admin who has Face ID or an authenticator app but used only the password.

    Without this check, somebody with a stolen admin password could add a device of their own (or
    remove the real one) and so get around the stronger sign-in the admin pages ask for.
    """
    return (user["role"] in STAFF and not session.get("strong") and has_second_factor(user))


PROVE_FIRST = ("Admin accounts can change this only after signing in with a passkey or an "
               "authenticator code. Log out and sign in that way first.")


def log_in(user, strong=False):
    """Start a fresh session for a user (a new session id and CSRF token every time).

    ``strong`` notes that Face ID or an authenticator code was used, not only the password.
    """
    session.clear()
    session["strong"] = bool(strong)
    session["uid"] = user["id"]
    session["sv"] = session_version(user["pw_hash"])
    session.permanent = True


NO_LOGIN_NEEDED = ("static", "palette_css")  # the same for everyone: no database lookup
QUIZ_ENDPOINTS = ("quiz.play", "quiz.answer")  # pages that read the round in progress


def load_user():
    """before_request: put the logged-in user (or None) on ``g``."""
    g.user = None
    uid = session.get("uid")
    if uid is None or request.endpoint in NO_LOGIN_NEEDED:
        return
    repo = get_repo()
    quiz_page = request.endpoint in QUIZ_ENDPOINTS
    row = repo.users.by_id_with_round(uid) if quiz_page else repo.users.by_id(uid)
    if row is None or session.get("sv") != session_version(row["pw_hash"]):
        session.clear()
        return
    if row["disabled"]:  # ends the sessions that were open when the account was disabled
        session.clear()
        flash("This account is disabled. Please contact the site owner.", "error")
        return
    if quiz_page:
        repo.learning.prefetched(uid, row["round_state"])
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
    if not switches.can_register():
        return render_template("message.html", title="Registration is closed",
                               text="Ask the site owner for an account."), 403
    if request.method == "POST":
        error = None if turnstile.passed() else turnstile.message()
        error = error or _registration_error(request.form)
        if error is None:
            user = create_user(get_repo().users, request.form["username"].strip(),
                               request.form["password"], request.form.get("email", "").strip())
            mailing.send_verification(user)
            mailing.login_alert(user)  # records this browser; the first one sends nothing
            log_in(user)
            if user["email"] and mailing.mail_on():
                flash("We have sent you an e-mail. Open the link in it to confirm your address, "
                      "and we will send you a short introduction to the app.", "info")
            return redirect(url_for("quiz.menu"))
        flash(error, "error")
    return render_template("register.html", needs_code=bool(config["INVITE_CODE"]))


def _registration_error(form):
    """What is wrong with a registration form, or None when the account can be made."""
    config = current_app.config
    if config["INVITE_CODE"] and form.get("invite", "").strip() != config["INVITE_CODE"]:
        return "That invite code is not right."
    return account_problem(form) or email_problem(form.get("email", "").strip())


def account_problem(form):
    """What is wrong with the name and the passwords for a new account, or None."""
    username, password = form.get("username", "").strip(), form.get("password", "")
    if not USERNAME_RE.match(username):
        return "Usernames have 3-30 letters, digits, dots, dashes or underscores."
    if password != form.get("confirm", ""):
        return "The two passwords differ."
    problem = password_problem(username, password)
    if problem:
        return problem
    if get_repo().users.by_name(username):
        return "That username is taken."
    return None


def email_problem(email, own_id=None):
    """Why an e-mail address cannot be used, or None (an empty address is fine)."""
    if not email:
        return None
    if not valid_address(email):
        return "That e-mail address does not look right."
    other = get_repo().users.by_email(email)
    if other and other["id"] != own_id:
        return "That e-mail address is already used by another account."
    return None


def finish_login(user, target, strong=False):
    """Log the user in for good (after the password and, if set, the authenticator code)."""
    log_in(user, strong)
    mailing.login_alert(user)
    return redirect(safe_next(target))


def _password_accepted(user):
    """The name and password are right: refuse, ask for the code, or log in."""
    problem = refusal(user)
    if problem:
        flash(problem, "error")
        return render_template("login.html"), 403
    target, how = request.args.get("next"), second_step(user)
    if how is None:
        return finish_login(user, target)
    if how == "mail" and not mail_code(user):
        flash("We already sent several codes. Please wait 15 minutes and try again.", "error")
        return render_template("login.html"), 429
    session.clear()
    session["pending"] = {"uid": user["id"], "ts": time.time(), "next": safe_next(target),
                          "how": how}
    return redirect(url_for("twofactor.login_step"))


@bp.route("/login", methods=["GET", "POST"])
def login():
    """Log in; repeated failures lock the name and the address for a while."""
    if request.method == "POST":
        if not turnstile.passed():
            flash(turnstile.message(), "error")
            return render_template("login.html"), 400
        guard = get_repo().guard
        username = request.form.get("username", "").strip()
        ip_address = request.remote_addr or "?"
        if throttled(guard, username.lower(), ip_address):
            flash("Too many failed attempts. Please wait 15 minutes and try again.", "error")
            return render_template("login.html"), 429
        user = get_repo().users.by_name(username)
        valid = check_password_hash(user["pw_hash"] if user else DUMMY_HASH,
                                    request.form.get("password", ""))
        if user and valid:
            return _password_accepted(user)
        record_attempt(guard, username.lower(), ip_address)
        flash("Wrong username or password.", "error")
    return render_template("login.html")


@bp.post("/logout")
def logout():
    """End the session."""
    session.clear()
    return redirect(url_for("auth.login"))
