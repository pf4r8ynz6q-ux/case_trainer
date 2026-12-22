"""The welcome message for new users: what the pages of the app are for.

Everybody gets it once. A new user with an e-mail address gets it as an e-mail, as soon as the
address is confirmed (web/recover.py). Everybody else sees the same text as a page before the quiz
menu opens for the first time: users without an address, and those who have not confirmed theirs
within a day. ``users.welcomed`` remembers that it is done; it is 1 for all accounts that are
older than this feature.

The page stays available under Settings, Account, "How the app works". The text is in welcome.ini.
"""
from datetime import datetime, timezone
from pathlib import Path

from flask import Blueprint, current_app, g, render_template, url_for

from casetrainer import core, refdata
from web import mailing
from web.auth import login_required
from web.db import get_repo

bp = Blueprint("welcome", __name__)
TEXT_FILE = Path(__file__).with_name("welcome.ini")


def load(site, path=TEXT_FILE):
    """The text of welcome.ini as {"subject", "intro", "cards": [{"title", "text", ...}]}."""
    ini = core.read_ini(path)
    sections = [{key: " ".join(value.split()).replace("{site}", site)
                 for key, value in ini[name].items()} for name in ini.sections()]
    return {**sections[0], "cards": sections[1:]}


def text():
    """The text of this site."""
    return current_app.extensions["welcome"]


def _waiting(user):
    """True while the confirmation link of this new user still works: the e-mail comes with it."""
    if not mailing.mail_on() or not user["email"] or user["email_verified"]:
        return False
    age = datetime.now(timezone.utc) - datetime.fromisoformat(user["created"])
    return age.total_seconds() < mailing.TTL["verify"]


def due(user):
    """True when this user should see the page now, before the quiz menu."""
    return not user["welcomed"] and not _waiting(user)


def _done(user):
    """Remember that this user has got the message."""
    get_repo().users.set_switch(user["id"], "welcomed", True)


def _plain(words):
    """The text for the e-mail: bold words (names of buttons and quizzes) stand in quotes."""
    return "".join(f'"{piece}"' if strong else piece for piece, strong in refdata.split_bold(words))


def mail_lines():
    """The message as the lines of an e-mail. Every paragraph is one line, so that it fits any
    screen."""
    lines, last = [_plain(text()["intro"])], None
    for card in text()["cards"]:
        lines += ["", card["title"].upper(), _plain(card["text"])]
        if card.get("page") not in (None, last):  # not the same address twice in a row
            last = card["page"]
            lines.append(mailing.base_url() + url_for(last))
    return lines + ["", 'You can read this again at any time: Settings, "How the app works".']


def send(user):
    """E-mail the message to a new user whose address was just confirmed. True if it was sent."""
    if user["welcomed"] or not mailing.mail_on():
        return False
    _done(user)
    mailing.send_welcome(user, text()["subject"], mail_lines())
    return True


@bp.get("/welcome")
@login_required
def page():
    """The message as a page, with a link to everything it describes."""
    is_new = due(g.user)  # else opened from the settings; an e-mail may still be to come
    if is_new:
        _done(g.user)
    return render_template("welcome.html", text=text(), is_new=is_new)
