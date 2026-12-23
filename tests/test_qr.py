"""The QR code of the two-factor page (web/qr.py)."""
import hashlib
import re

import pytest  # pylint: disable=import-error

from test_web import post, register, repo_of
from web import qr, totp


@pytest.mark.parametrize("text, size, digest", [
    ("Grüße", 21, "4d36e0c9699022ad"),  # version 1
    ("Case Trainer " * 11, 49, "642e58216a6fa992"),  # version 8: blocks of two lengths
    ("Case Trainer " * 16, 57, "2e3615fffdf17d13")])  # version 10: a longer note of the length
def test_codes_are_the_ones_another_program_draws(text, size, digest):
    """These were compared with OpenCV's encoder, field by field, and read by its decoder."""
    rows = qr.rows_of(text)
    assert len(rows) == size and {len(row) for row in rows} == {size}
    assert hashlib.sha256("\n".join(rows).encode()).hexdigest()[:16] == digest


def test_the_drawing_covers_every_dark_field_inside_a_white_border():
    """The path is made of strips one field high."""
    rows, picture = qr.rows_of("hello"), qr.drawing("hello")
    assert picture["size"] == len(rows) + 8
    strips = re.findall(r"M(\d+) (\d+)h(\d+)v1h-(\d+)z", picture["path"])
    assert all(there == back for _x, _y, there, back in strips)
    drawn = {(int(x) + i - 4, int(y) - 4) for x, y, length, _ in strips for i in range(int(length))}
    assert drawn == {(x, y) for y, row in enumerate(rows) for x, dark in enumerate(row)
                     if dark == "1"}


def test_the_longest_name_still_fits_and_longer_texts_are_refused():
    """Names have up to 30 characters."""
    address = totp.uri(totp.new_secret(), "x" * 30, "Case Trainer")
    assert len(qr.rows_of(address)) <= 57
    with pytest.raises(ValueError):
        qr.rows_of("x" * 214)


def test_the_page_shows_the_code_only_while_setting_up(app, client):
    """It holds the same address as the link; before and after there is nothing to scan."""
    register(client)
    assert "<svg viewBox" not in client.get("/account/2fa").get_data(as_text=True)
    post(client, "/account/2fa/start", page="/account/2fa")
    secret = repo_of(app).users.by_name("alice")["totp_secret"]
    page = client.get("/account/2fa").get_data(as_text=True)
    assert qr.drawing(totp.uri(secret, "alice", "Case Trainer"))["path"] in page
    repo_of(app).users.set_totp(1, secret, True)
    page = client.get("/account/2fa").get_data(as_text=True)
    assert "QR code" not in page and secret not in page
