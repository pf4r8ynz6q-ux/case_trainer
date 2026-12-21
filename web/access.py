"""Accessibility settings: kept in a cookie on this device, so they work before anyone logs in."""
from flask import Blueprint, current_app, flash, g, redirect, render_template, request, url_for

bp = Blueprint("access", __name__, url_prefix="/access")

COOKIE = "ct_access"
YEAR = 365 * 24 * 3600
SIZES = {"normal": "", "large": "a11y-large", "largest": "a11y-largest"}
FLAGS = {"reading": "a11y-reading", "targets": "a11y-targets", "focus": "a11y-focus"}
DEFAULTS = {"size": "normal", "reading": False, "targets": False, "focus": False,
            "announce": True}


def parse(raw):
    """Read the cookie; anything not recognised falls back to the default."""
    prefs = dict(DEFAULTS)
    for part in (raw or "").split(","):
        key, _, value = part.partition("=")
        if key == "size" and value in SIZES:
            prefs["size"] = value
        elif key in FLAGS or key == "announce":
            if value in ("0", "1"):
                prefs[key] = value == "1"
    return prefs


def load():
    """Before each request: note the settings on ``g`` for the templates."""
    g.access = parse(request.cookies.get(COOKIE, ""))


def classes():
    """The CSS classes for the <html> element."""
    prefs = getattr(g, "access", DEFAULTS)
    names = [SIZES[prefs["size"]]] + [name for key, name in FLAGS.items() if prefs[key]]
    return " ".join(name for name in names if name)


def announce_on():
    """Whether messages should be read out by screen readers."""
    return getattr(g, "access", DEFAULTS)["announce"]


@bp.get("/")
def page():
    """The settings form: reachable before logging in."""
    return render_template("access.html", p=getattr(g, "access", DEFAULTS))


@bp.post("/")
def save():
    """Save the settings in a cookie for this device (the reset button restores the defaults)."""
    form = request.form
    if form.get("reset"):
        prefs = dict(DEFAULTS)
    else:
        prefs = {"size": form.get("size", "normal") if form.get("size") in SIZES else "normal",
                 "reading": "reading" in form, "targets": "targets" in form,
                 "focus": "focus" in form, "announce": "announce" in form}
    value = ",".join([f"size={prefs['size']}"] +
                     [f"{key}={int(prefs[key])}" for key in (*FLAGS, "announce")])
    response = redirect(url_for("access.page"))
    response.set_cookie(COOKIE, value, max_age=YEAR, samesite="Lax", httponly=True,
                        secure=current_app.config["BASE_URL"].startswith("https://"))
    flash("Reset to the default settings." if form.get("reset") else
          "Saved. These settings apply on this device.", "info")
    return response
