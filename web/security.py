"""CSRF protection and security headers."""
import hmac
import secrets

from flask import abort, g, request, session

VERSIONED = ("static", "palette_css")  # asked for as /static/x.css?v=<hash of the file>
CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
)
CLOUDFLARE = "https://challenges.cloudflare.com"
CSP_TURNSTILE = (CSP.replace("script-src 'self';", f"script-src 'self' {CLOUDFLARE};")
                 + f"; frame-src {CLOUDFLARE}; connect-src 'self' {CLOUDFLARE}")


def csrf_token():
    """The session's CSRF token (created on first use); put it in every form."""
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


def check_csrf():
    """Reject any state-changing request that does not carry the session's token."""
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    sent = request.form.get("_csrf", "")
    if not hmac.compare_digest(sent, session.get("csrf", "")) or not sent:
        abort(400, "The form expired. Go back, reload the page and try again.")


def add_headers(response):
    """Headers that switch off whole classes of browser attacks; pages are not cached."""
    response.headers["Content-Security-Policy"] = CSP_TURNSTILE if g.get("turnstile") else CSP
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["X-Frame-Options"] = "DENY"
    if request.endpoint in VERSIONED and request.args.get("v") and response.status_code == 200:
        # the address holds a hash of the content, so a changed file has a new address
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    elif request.endpoint != "static":
        response.headers["Cache-Control"] = "no-store"
    return response


def init_security(app):
    """Wire CSRF checking, the template helper and the headers into the app."""
    app.before_request(check_csrf)
    app.after_request(add_headers)
    app.jinja_env.globals["csrf_token"] = csrf_token
