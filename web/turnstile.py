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

from flask import current_app, g, request
from markupsafe import Markup, escape

SCRIPT = "https://challenges.cloudflare.com/turnstile/v0/api.js"
VERIFY = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
FIELD = "cf-turnstile-response"
TIMEOUT = 5  # seconds
MESSAGE = "Please complete the check and try again."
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


def _ask_cloudflare(secret, answer, address):
    """Cloudflare's verdict as a dict (``{"success": bool, ...}``); OSError when unreachable."""
    fields = {"secret": secret, "response": answer}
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
    answer = request.form.get(FIELD, "")[:2048]
    if not answer:
        return False
    try:
        verdict = _ask_cloudflare(current_app.config["TURNSTILE_SECRET"], answer,
                                  request.remote_addr)
    except (OSError, ValueError) as error:  # URLError and timeouts are OSErrors
        log.warning("Turnstile could not be checked: %s", type(error).__name__)
        return False
    if not verdict.get("success"):
        log.info("Turnstile refused an answer: %s", verdict.get("error-codes"))
    return bool(verdict.get("success"))
