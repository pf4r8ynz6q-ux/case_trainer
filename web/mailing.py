"""The e-mails the site sends: links, notices and the single-use tokens behind the links."""
import hashlib
import hmac
import secrets
import time
from ipaddress import ip_address, ip_network

from flask import current_app, request

from web.db import get_repo
from web.repo import Token

TTL = {  # seconds a link or code works
    "verify": 24 * 3600, "reset": 30 * 60, "login": 10 * 60, "invite": 10 * 60}
NOT_YOU = "If this was not you, reset your password now and contact the site owner."


def mail_on():
    """True when this site can send e-mail (the e-mail features show up only then)."""
    return current_app.extensions["mailer"].mode != "off"


def base_url():
    """The public address links point to: CT_BASE_URL, never the request's Host header."""
    return (current_app.config["BASE_URL"] or request.url_root).rstrip("/")


def hash_token(token):
    """What is stored for a token: its SHA-256 (the token itself exists only in the e-mail)."""
    return hashlib.sha256(token.encode()).hexdigest()


def issue_token(user, kind, data=""):
    """Create a single-use token, replacing older ones of the kind; returns the secret text."""
    token = secrets.token_urlsafe(32)
    get_repo().guard.add_token(
        Token(user["id"], kind, hash_token(token), data, time.time() + TTL[kind]))
    return token


def _send(address, subject, lines):
    """Send one message signed with the site name."""
    site = current_app.config["SITE_NAME"]
    body = "\n".join(lines) + f"\n\n-- {site}\n"
    current_app.extensions["mailer"].send(address, f"{site}: {subject}", body)


def send_verification(user):
    """E-mail the link that proves the address on file is the user's."""
    if not mail_on() or not user["email"]:
        return
    token = issue_token(user, "verify", user["email"].lower())
    _send(user["email"], "confirm your e-mail address", [
        f"Hello {user['username']},", "",
        "Please confirm this address so you can reset your password by e-mail later:", "",
        f"{base_url()}/verify/{token}", "",
        "The link works for 24 hours. If you did not create this account, ignore this message."])


def send_welcome(user, subject, lines):
    """E-mail the welcome message (web/welcome.py)."""
    _send(user["email"], subject, [f"Hello {user['username']},", ""] + lines)


def send_reset(user):
    """E-mail the link for choosing a new password (valid for 30 minutes, usable once)."""
    token = issue_token(user, "reset", user["email"].lower())
    _send(user["email"], "reset your password", [
        f"Hello {user['username']},", "",
        "Someone asked to reset the password of your account. To choose a new one, open this",
        "link within 30 minutes:", "", f"{base_url()}/reset/{token}", "",
        "If that was not you, ignore this message: your password stays as it is."])


def can_mail(user):
    """True when e-mail reaches this user: the site can send, and the address is confirmed."""
    return bool(mail_on() and user["email"] and user["email_verified"])


def _code_hash(user, code):
    """What is stored for a login code: keyed, because six digits are quickly tried out."""
    key = current_app.config["SECRET_KEY"]
    key = key.encode() if isinstance(key, str) else key
    digits = "".join(ch for ch in code if ch.isdigit())
    return hmac.new(key, f"login|{user['id']}|{digits}".encode(), "sha256").hexdigest()


def send_login_code(user):
    """E-mail a six-digit code for the second step of a login; an older code stops working.

    The code is not in the subject: subjects are written to the log.
    """
    code = f"{secrets.randbelow(10 ** 6):06d}"
    get_repo().guard.add_token(Token(user["id"], "login", _code_hash(user, code), "",
                                     time.time() + TTL["login"]))
    _send(user["email"], "your login code", [
        f"Hello {user['username']},", "", f"Your login code is {code}", "",
        "It works once, for 10 minutes. Somebody just used your password to log in. If that was",
        "not you, do not pass the code on, and change your password."])


def accept_login_code(user, code):
    """True if this is the user's current code. It is used up by this."""
    found = get_repo().guard.take_token("login", _code_hash(user, code), time.time())
    return found is not None


def send_invite(address, sender, token, owner=None):
    """E-mail an admin link (web/invites.py). ``owner`` = the account that has this address."""
    minutes = TTL["invite"] // 60
    todo = (f"Open this link within {minutes} minutes and log in as {owner['username']} to accept:"
            if owner else f"Open this link and create your account within {minutes} minutes:")
    _send(address, "you are invited as an admin", [
        f"Hello {owner['username']}," if owner else "Hello,", "",
        f"{sender} invites you to help run {current_app.config['SITE_NAME']} as an admin. "
        + todo, "",
        f"{base_url()}/join/{token}", "",
        f"The link works once. If it has run out, ask {sender} for a new one.", "",
        "If you did not expect this message, ignore it. Nothing changes unless the link is "
        "used."])


def notify(user, subject, lines, ending=NOT_YOU):
    """A short notice to a verified address (password changed, e-mail changed ...)."""
    if can_mail(user):
        _send(user["email"], subject, [f"Hello {user['username']},", ""] + lines + ["", ending])


def _network(address):
    """The visitor's network, coarse on purpose: /24 for IPv4, /48 for IPv6."""
    try:
        parsed = ip_address(address or "")
    except ValueError:
        return "?"
    return str(ip_network(f"{parsed}/{24 if parsed.version == 4 else 48}", strict=False))


def _fingerprint(user_id):
    """A keyed hash of the browser and network; nothing readable is stored."""
    agent = request.headers.get("User-Agent", "")[:200]
    key = current_app.config["SECRET_KEY"]
    key = key.encode() if isinstance(key, str) else key
    text = f"{user_id}|{agent}|{_network(request.remote_addr)}"
    return hmac.new(key, text.encode(), "sha256").hexdigest()


def login_alert(user):
    """Remember this browser; e-mail the user when a login comes from one not seen before.

    The first login after the account is created, and logins from browsers seen before,
    send nothing.
    """
    state = get_repo().guard.note_device(user["id"], _fingerprint(user["id"]), time.time())
    if state != "new" or not user["login_alerts"]:
        return
    agent = "".join(ch for ch in request.headers.get("User-Agent", "unknown")[:100]
                    if ch.isprintable())
    notify(user, "new login to your account", [
        "Your account was just used to log in from a browser we have not seen before.", "",
        f"Time (UTC): {time.strftime('%Y-%m-%d %H:%M', time.gmtime())}",
        f"Network: {_network(request.remote_addr)}", f"Browser: {agent}"])
