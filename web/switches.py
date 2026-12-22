"""Site-wide switches a super user or admin changes while the site runs (see web/panel.py).

``registration`` and ``logins`` can be off, and the whole site can be locked for maintenance. They
are kept in the ``settings`` table. The values are remembered for a few seconds, so an ordinary
page does not cost an extra trip to the database.
"""
import time

from flask import current_app, g, render_template, request

from web.db import get_repo

CACHE_SECONDS = 20
NAMES = ("registration", "logins", "locked")
MAX_NOTE = 300
# What still answers while the site is locked: the way in for the super user, and the look
OPEN_WHEN_LOCKED = ("static", "palette_css", "manifest", "access.page", "access.save",
                    "auth.login", "auth.logout", "twofactor.login_step",
                    "twofactor.resend", "passkey.login_options", "passkey.login_verify")


def _defaults():
    """The values before anyone has used the panel (CT_REGISTRATION is the starting point)."""
    return {"registration": current_app.config["REGISTRATION"] != "closed", "logins": True,
            "locked": False, "note": ""}


def current():
    """The switches now: registration, logins, locked (True / False) and note (text)."""
    if "switches" not in g:
        until, stored = current_app.extensions.get("switches", (0, {}))
        if until <= time.monotonic():
            stored = get_repo().admin.settings()
            current_app.extensions["switches"] = (time.monotonic() + CACHE_SECONDS, stored)
        values = _defaults()
        values.update({name: stored[name] == "1" for name in NAMES if name in stored})
        values["note"] = stored.get("note", "")
        g.switches = values
    return g.switches


def change(name, value):
    """Store a switch (True / False) or the maintenance note, and use it from now on."""
    text = value[:MAX_NOTE] if name == "note" else str(int(bool(value)))
    get_repo().admin.set_setting(name, text)
    current_app.extensions.pop("switches", None)
    g.pop("switches", None)


def can_register():
    """New accounts are logged in straight away, so switching logins off closes this as well."""
    return current()["registration"] and current()["logins"]


def gate():
    """before_request: while the site is locked everyone but a super user gets one plain page."""
    if request.endpoint in OPEN_WHEN_LOCKED or not current()["locked"]:
        return None
    if g.user is not None and g.user["role"] == "super":
        return None
    g.user = None  # the page then has no menu: nothing in it would work
    return render_template("maintenance.html", note=current()["note"]), 503, {"Retry-After": "600"}
