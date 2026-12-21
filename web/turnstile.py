"""Cloudflare Turnstile: a check that a visitor is a person, on the forms bots like to attack.

Turn it on by setting ``CT_TURNSTILE_SITE_KEY`` (public) and ``CT_TURNSTILE_SECRET`` (a secret,
``npx wrangler secret put CT_TURNSTILE_SECRET``). Without both, nothing changes. The login,
registration and "forgot password" forms then show the widget, and the server asks Cloudflare
whether the answer is genuine before it looks at anything else in the form.
"""
import json
import logging
import urllib.error
import urllib.parse
import urllib.request
import uuid

from flask import current_app, g, request
from markupsafe import Markup, escape

SCRIPT = "https://challenges.cloudflare.com/turnstile/v0/api.js"
VERIFY = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
FIELD = "cf-turnstile-response"
TIMEOUT = 8  # seconds per try
TRIES = 2  # a container that just woke up may need a moment for its first outside connection
REFUSED = "The human check did not go through. Please complete it again and resubmit."
UNREACHABLE = ("The human check could not be confirmed just now (a connection problem). "
               "Please try again.")
MESSAGE = REFUSED  # kept for older callers
log = logging.getLogger("case_trainer.turnstile")


def enabled():
    """True when both keys are set."""
    config = current_app.config
    return bool(config.get("TURNSTILE_SITE") and config.get("TURNSTILE_SECRET"))


def widget():
    """The HTML for a form (empty when off); the page may then load Cloudflare's script."""
    if not enabled():
        return ""
    g.turnstile = True  # security.py then adds Cloudflare to this page's content security policy
    site = escape(current_app.config["TURNSTILE_SITE"])
    return Markup(f'<div class="cf-turnstile" data-sitekey="{site}" data-theme="auto"></div>'
                  f'<script src="{SCRIPT}" async defer></script>')


def _ask_cloudflare(secret, answer, address, key=None):
    """Cloudflare's verdict as a dict (``{"success": bool, ...}``); OSError when unreachable.
    ``key`` (idempotency key) lets the same answer be checked again after a lost reply."""
    fields = {"secret": secret, "response": answer}
    if key:
        fields["idempotency_key"] = key
    if address:
        fields["remoteip"] = address
    data = urllib.parse.urlencode(fields).encode()
    request_out = urllib.request.Request(VERIFY, data=data)
    with urllib.request.urlopen(request_out, timeout=TIMEOUT) as reply:
        return json.loads(reply.read())


def passed():
    """True when Turnstile is off or the submitted answer is genuine.

    If Cloudflare cannot be reached the answer is refused: a form that skips the check
    whenever the check is down is not protected.
    """
    if not enabled():
        return True
    g.turnstile_problem = REFUSED
    answer = request.form.get(FIELD, "")[:2048]
    if not answer:
        return False
    verdict = _verdict(answer)
    if verdict is None:
        g.turnstile_problem = UNREACHABLE
        return False
    if not verdict.get("success"):
        log.warning("Turnstile refused an answer: %s", verdict.get("error-codes"))
    return bool(verdict.get("success"))


def _verdict(answer):
    """Cloudflare's verdict, asked up to TRIES times; None if it could not be reached. The same
    idempotency key on every try means a retry is not refused as a reused answer."""
    key = str(uuid.uuid4())
    for attempt in range(1, TRIES + 1):
        try:
            return _ask_cloudflare(current_app.config["TURNSTILE_SECRET"], answer,
                                   request.remote_addr, key)
        except (OSError, ValueError) as error:  # URLError and timeouts are OSErrors
            log.warning("Turnstile could not be checked (try %d of %d): %s", attempt, TRIES,
                        type(error).__name__)
    return None


def message():
    """What to tell the visitor after ``passed()`` said no."""
    return g.get("turnstile_problem", REFUSED)
