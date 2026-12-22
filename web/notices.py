"""Notifications: messages from the admins that every user can read, close and delete.

Admins write them on the admin pages (web/panel.py) and choose how long they are shown. The newest
unread one stands at the top of the page until it is closed; the bell in the header leads to the
list. Nothing is e-mailed.

What a user has read or deleted is kept in ``users.notice_marks`` as ``{"12": "read"}``. The user
is loaded for every page anyway and the notifications come with the site switches
(web/switches.py), so no page needs an extra trip to the database for them.
"""
import json

from flask import Blueprint, abort, g, jsonify, redirect, render_template, request, url_for

from web import switches
from web.auth import login_required, safe_next
from web.db import get_repo

bp = Blueprint("notices", __name__, url_prefix="/notifications")
READ, DELETED = "read", "deleted"
KINDS = (("news", "News"), ("important", "Important"))
KEEP_MARKS = 60  # marks per user: enough for all notifications that are shown at the same time
# No window here: during a round and on the welcome page it would be in the way, and the list shows
# everything itself
QUIET = ("quiz.play", "quiz.answer", "notices.inbox", "welcome.page")
ACTIONS = {"read": READ, "unread": None, "delete": DELETED}


def _marks():
    """{notification id as text: READ or DELETED} of the user who is logged in."""
    if "notice_marks" not in g:
        g.notice_marks = json.loads(g.user["notice_marks"] or "{}")
    return g.notice_marks


def inbox_rows():
    """The user's notifications, newest first, each with ``unread``."""
    if g.get("user") is None:  # also on an error page that comes before the login is looked at
        return []
    if "notices" not in g:
        marks = _marks()
        g.notices = [{**notice, "unread": str(notice["id"]) not in marks}
                     for notice in switches.notices() if marks.get(str(notice["id"])) != DELETED]
    return g.notices


def unread_count():
    """The number on the bell."""
    return sum(notice["unread"] for notice in inbox_rows())


def window():
    """The notification for the top of this page, or None: unread, important ones first."""
    if request.endpoint in QUIET:
        return None
    waiting = [notice for notice in inbox_rows() if notice["unread"]]
    return max(waiting, key=lambda notice: (notice["kind"] == "important", notice["id"]),
               default=None)


def _mark(ids, mark):
    """Store a mark (None = unread again) for some notifications."""
    marks = _marks()
    for notice_id in ids:
        marks.pop(str(notice_id), None)
        if mark:
            marks[str(notice_id)] = mark
    g.pop("notices", None)
    newest = sorted(marks, key=int)[-KEEP_MARKS:]
    get_repo().users.set_notice_marks(
        g.user["id"], json.dumps({name: marks[name] for name in newest}) if newest else "")


@bp.get("/")
@login_required
def inbox():
    """All notifications that are shown at the moment."""
    return render_template("notices.html", rows=inbox_rows())


@bp.post("/<int:notice_id>/<action>")
@login_required
def act(notice_id, action):
    """Mark one as read or unread, or delete it from this user's list."""
    if action not in ACTIONS:
        abort(404)
    if any(notice["id"] == notice_id for notice in inbox_rows()):  # else it has ended meanwhile
        _mark([notice_id], ACTIONS[action])
    if request.headers.get("X-Live") == "1":  # app.js has closed the window already
        return jsonify(unread=unread_count())
    if request.form.get("stay"):  # the window at the top was closed: back to the same page
        return redirect(safe_next(request.form["stay"]))
    return redirect(url_for("notices.inbox"))


@bp.post("/read-all")
@login_required
def read_all():
    """Mark everything as read."""
    _mark([notice["id"] for notice in inbox_rows() if notice["unread"]], READ)
    return redirect(url_for("notices.inbox"))


def read_counts(notices):
    """{notification id: how many users have read or deleted it} and the number of accounts."""
    stored, accounts = get_repo().notices.marks()
    seen = [set(json.loads(text)) for text in stored]
    return {notice["id"]: sum(str(notice["id"]) in ids for ids in seen)
            for notice in notices}, accounts
