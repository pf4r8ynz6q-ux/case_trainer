"""Notifications (web/notices.py, web/panel.py): written by admins, read by everyone."""
import json
import re
import time

import pytest  # pylint: disable=import-error

from test_panel import ALICE, HELPER, ROOT, sign_in
from test_panel import staffed_fixture  # noqa: F401  pylint: disable=unused-import
from test_web import post, repo_of

TEXT = {"title": "New quizzes", "body": "See **B2** at https://example.org/b2 now", "kind": "news",
        "limit": "1w"}
WINDOW = 'aria-label="Notification">'


@pytest.fixture(name="helper")
def helper_fixture(staffed):
    """An ordinary admin at the admin pages."""
    return sign_in(staffed, HELPER)


@pytest.fixture(name="alice")
def alice_fixture(staffed):
    """An ordinary user."""
    return sign_in(staffed, ALICE, strong=False)


def send(client, **changes):
    """Write a notification with the form of the admin page."""
    return post(client, "/admin/notifications", {**TEXT, **changes}, page="/account/")


def page(client, path="/quizzes"):
    """The text of a page."""
    return client.get(path).get_data(as_text=True)


def unread(client):
    """The number on the bell (0 when it is hidden)."""
    hidden, number = re.search(r'class="count" aria-hidden="true"( hidden)?>(\d+)<',
                               page(client, "/stats")).groups()
    return 0 if hidden else int(number)


def press(client, notice_id, action, **kwargs):
    """Use one of the buttons of the list or of the window."""
    return post(client, f"/notifications/{notice_id}/{action}", {"stay": "/stats"}
                if action == "read" else {}, page="/account/", **kwargs)


# ---------- users ----------
def test_window_and_list(staffed, helper, alice):
    """At the top until it is closed, then only in the list; the other users still see it."""
    assert WINDOW not in page(alice) and unread(alice) == 0
    assert send(helper).status_code == 302
    html = page(alice)
    assert WINDOW in html and "New quizzes" in html and "<strong>B2</strong>" in html
    assert re.search(r'<a href="https://example\.org/b2"[^>]*rel="noopener[^"]*"', html)
    assert unread(alice) == 1
    assert press(alice, 1, "read").headers["Location"].endswith("/stats")
    assert WINDOW not in page(alice) and unread(alice) == 0
    assert "Mark as unread" in page(alice, "/notifications/")
    assert WINDOW in page(helper)
    press(alice, 1, "unread")
    assert unread(alice) == 1
    press(alice, 1, "delete")
    assert "New quizzes" not in page(alice, "/notifications/") and unread(alice) == 0
    assert json.loads(repo_of(staffed).users.by_name(ALICE)["notice_marks"]) == {"1": "deleted"}


def test_important_first_and_all_at_once(helper, alice):
    """One window at a time: the important one, else the newest. The script gets the count."""
    for title, kind in (("First", "important"), ("Second", "news"), ("Third", "news")):
        send(helper, title=title, kind=kind)
    html = page(alice)
    assert html.count(WINDOW) == 1 and "<strong>First</strong>" in html
    assert "See all 3 notifications" in html
    answer = press(alice, 1, "read", headers={"X-Live": "1"})
    assert answer.get_json() == {"unread": 2}
    assert "<strong>Third</strong>" in page(alice)
    post(alice, "/notifications/read-all", page="/account/")
    assert unread(alice) == 0 and WINDOW not in page(alice)


def test_no_window_during_a_round(helper, alice):
    """The question comes first; the bell still counts."""
    send(helper)
    post(alice, "/start/200_cases_mixed", page="/quizzes")
    html = page(alice, "/quiz")
    assert WINDOW not in html and ">1</span></a>" in html
    assert WINDOW not in page(alice, "/notifications/")


def test_text_is_escaped_and_the_way_back_stays_on_the_site(helper, alice):
    """Neither the text nor the address of the page can carry something in."""
    send(helper, title="<img src=x>", body="<script>alert(1)</script>")
    html = page(alice)
    assert "<script>alert" not in html and "<img src=x>" not in html
    for target in ("https://evil.example/", "//evil.example/"):
        answer = post(alice, "/notifications/1/read", {"stay": target}, page="/account/")
        assert "evil" not in answer.headers["Location"]
    assert post(alice, "/notifications/1/explode", page="/account/").status_code == 404


# ---------- the time limit ----------
def test_it_ends_by_itself(staffed, helper, alice):
    """After its time nobody sees it; the admins can show it again."""
    send(helper, limit="1h")
    row = repo_of(staffed).notices.get(1)
    assert 3500 < row["ends"] - time.time() <= 3600
    repo_of(staffed).notices.change(1, {**dict(row), "ends": time.time() - 1})
    staffed.extensions.pop("switches", None)
    assert WINDOW not in page(alice) and "New quizzes" not in page(alice, "/notifications/")
    assert "Ended" in page(helper, "/admin/notifications")
    post(helper, "/admin/notifications/1", {**TEXT, "limit": "open"}, page="/account/")
    assert repo_of(staffed).notices.get(1)["ends"] == 0 and WINDOW in page(alice)


def test_one_that_ends_while_the_site_remembers_it(staffed, helper, alice):
    """The remembered list is checked against the clock as well."""
    send(helper)
    assert WINDOW in page(alice)
    until, (switches, notices) = staffed.extensions["switches"]
    ended = [{**notice, "ends": time.time() - 1} for notice in notices]
    staffed.extensions["switches"] = (until, (switches, ended))
    assert WINDOW not in page(alice)


# ---------- admins ----------
def test_change_end_and_delete(staffed, helper, alice):
    """Changing keeps the end unless another one is chosen; everything is in the log."""
    send(helper)
    ends = repo_of(staffed).notices.get(1)["ends"]
    post(helper, "/admin/notifications/1", {**TEXT, "title": "Better", "limit": "keep"},
         page="/account/")
    row = repo_of(staffed).notices.get(1)
    assert row["title"] == "Better" and row["ends"] == ends and "Better" in page(alice)
    press(alice, 1, "read")
    assert "read by 1 of 3" in page(helper, "/admin/notifications")
    post(helper, "/admin/notifications/1/end", page="/account/")
    assert "Better" not in page(alice, "/notifications/")
    post(helper, "/admin/notifications/1/delete", page="/account/")
    assert repo_of(staffed).notices.get(1) is None
    assert helper.get("/admin/notifications/1").status_code == 404
    log = page(helper, "/admin/log")
    for action in ("sent", "changed", "ended", "deleted"):
        assert f"{action} the notification" in log


def test_what_is_missing_is_said_and_the_text_stays(staffed, helper):
    """No title, or too long: nothing is stored and nothing has to be typed again."""
    for changes in ({"title": " "}, {"title": "x" * 81}, {"body": "x" * 1001}):
        answer = send(helper, **changes)
        assert answer.status_code == 400
        assert "needs a title" in answer.get_data(as_text=True)
    assert "See **B2**" in send(helper, title="").get_data(as_text=True)
    assert not repo_of(staffed).notices.latest(5)


def test_only_admins_write(staffed, alice):
    """For everyone else the pages do not exist, with or without a notification."""
    assert send(alice).status_code == 404
    send(sign_in(staffed, ROOT))
    for path in ("", "/1"):
        assert alice.get(f"/admin/notifications{path}").status_code == 404
    for action in ("end", "delete"):
        assert post(alice, f"/admin/notifications/1/{action}", page="/account/").status_code == 404
    assert "/login" in staffed.test_client().get("/notifications/").headers["Location"]
