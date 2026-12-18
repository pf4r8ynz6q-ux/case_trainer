"""Makes the site installable: "Add to Home Screen" on iPhone and iPad, "Install" on Android and
desktop Chrome. The site then opens in its own window without browser controls.

This is only the web app manifest (name, icons, colours, start page). There is no service worker
on purpose: a worker that keeps pages offline can also keep serving stale ones after a deploy,
and a quiz that needs the server's saved round cannot work offline anyway.
"""
from flask import jsonify, url_for

LIGHT_BACKGROUND = "#fff8e1"
THEME_COLOUR = "#0f6b57"
ICONS = (("icons/icon-192.png", 192), ("icons/icon-512.png", 512))


def manifest():
    """The manifest as JSON (served at /manifest.webmanifest)."""
    data = {
        "name": "Case Trainer",
        "short_name": "Case Trainer",
        "description": "Practise German cases: Akkusativ, Dativ and more.",
        "id": "/",
        "start_url": "/quizzes",
        "scope": "/",
        "display": "standalone",
        "orientation": "any",
        "background_color": LIGHT_BACKGROUND,
        "theme_color": THEME_COLOUR,
        "icons": [{"src": url_for("static", filename=name), "sizes": f"{size}x{size}",
                   "type": "image/png", "purpose": "any"} for name, size in ICONS],
    }
    response = jsonify(data)
    response.headers["Content-Type"] = "application/manifest+json"
    return response
