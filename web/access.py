"""Accessibility settings: text size, colours and a few switches. Each one applies at once.

They are kept in a cookie, so they work before anyone logs in, and with the account, so they follow
the user to other devices. The account's settings win while somebody is logged in.
"""
from flask import Blueprint, abort, current_app, g, redirect, render_template, request, url_for

from web.db import get_repo
from web.looks import COLOURS

bp = Blueprint("access", __name__, url_prefix="/access")

COOKIE = "ct_access"
YEAR = 365 * 24 * 3600
SIZES = {"normal": "", "large": "a11y-large", "largest": "a11y-largest"}
CHOICES = {"size": SIZES, "colours": COLOURS}
FLAGS = {"reading": "a11y-reading", "targets": "a11y-targets", "focus": "a11y-focus",
         "announce": ""}
DEFAULTS = {"size": "normal", "colours": "standard", "reading": False, "targets": False,
            "focus": False, "announce": True}


def parse(raw):
    """Read stored settings; anything not recognised falls back to the default."""
    prefs = dict(DEFAULTS)
    for part in (raw or "").split(","):
        key, _, value = part.partition("=")
        if value in CHOICES.get(key, ()):
            prefs[key] = value
        elif key in FLAGS and value in ("0", "1"):
            prefs[key] = value == "1"
    return prefs


def as_text(prefs):
    """The settings the way they are stored: 'size=large,colours=standard,reading=1,...'."""
    return ",".join(f"{key}={prefs[key] if key in CHOICES else int(prefs[key])}"
                    for key in DEFAULTS)


def load():
    """Before each request: note the settings on ``g`` for the templates.

    An account without settings takes over those of the first browser that has some (and the
    colorblind switch of earlier versions of the site).
    """
    cookie = request.cookies.get(COOKIE, "")
    user = g.user
    if user is not None and user["access"]:
        g.access = parse(user["access"])
        return
    g.access = parse(cookie)
    if user is None:
        return
    if user["colorblind"] and g.access["colours"] == "standard":
        g.access["colours"] = "redgreen"
    if cookie or user["colorblind"]:
        get_repo().users.set_access(user["id"], as_text(g.access))


def _prefs():
    """The settings of this request (error pages can come before they are loaded)."""
    return g.get("access", DEFAULTS)


def classes():
    """The CSS classes for the <html> element."""
    prefs = _prefs()
    names = [SIZES[prefs["size"]]] + [name for key, name in FLAGS.items() if prefs[key]]
    return " ".join(name for name in names if name)


def colours():
    """The chosen colours for the ``data-cb`` attribute, or '' for the standard ones."""
    chosen = _prefs()["colours"]
    return "" if chosen == "standard" else chosen


def announce_on():
    """Whether messages should be read out by screen readers."""
    return _prefs()["announce"]


@bp.get("/")
def page():
    """The settings: reachable before logging in."""
    return render_template("access.html", p=_prefs(), colours=COLOURS)


@bp.post("/")
def save():
    """Change one setting (``name`` and ``value``), or go back to the defaults (``reset``)."""
    name, value = request.form.get("name", ""), request.form.get("value", "")
    prefs = dict(_prefs())
    if request.form.get("reset"):
        prefs, name = dict(DEFAULTS), "reset"
    elif value in CHOICES.get(name, ()):
        prefs[name] = value
    elif name in FLAGS and value in ("0", "1"):
        prefs[name] = value == "1"
    else:
        abort(400, "That setting does not exist.")
    text = as_text(prefs)
    if g.user is not None:
        get_repo().users.set_access(g.user["id"], text)
    response = redirect(url_for("access.page", _anchor=f"set-{name}"))
    response.set_cookie(COOKIE, text, max_age=YEAR, samesite="Lax", httponly=True,
                        secure=current_app.config["BASE_URL"].startswith("https://"))
    return response
