"""What makes a new password acceptable.

* Long: 12 characters, 15 for admins. There is no rule about capitals, digits or symbols, and no
  password runs out: both only lead people to the same few patterns (NIST SP 800-63B says so, too).
* Not easy to guess: no repeated parts, keyboard rows, very common words or the user's own name.
* Not known from a data leak. "Have I Been Pwned" keeps a list of leaked passwords. Only the first
  five characters of the password's SHA-1 hash are sent there; the answer is a list of all leaked
  hashes that begin like that, and the comparison happens here. The service needs no key.

This counts for new passwords only: nobody is locked out, and an old password works until it is
changed. web/static/password.js shows the same rules while somebody types.
"""
import hashlib
import logging
import urllib.request
from functools import lru_cache
from pathlib import Path

LONG, LONG_FOR_ADMINS, MOST = 12, 15, 128
LEAKED = "https://api.pwnedpasswords.com/range/"
TIMEOUT = 3  # seconds; nobody waits longer than that for the list
WORDS_FILE = Path(__file__).with_name("words.txt")
ROWS = ("abcdefghijklmnopqrstuvwxyz", "01234567890", "qwertyuiop", "qwertzuiop", "asdfghjkl",
        "yxcvbnm", "zxcvbnm")
COMMON = ("password", "passwort", "kennwort", "geheim", "hallo", "willkommen", "welcome", "login",
          "letmein", "iloveyou", "ichliebedich", "monkey", "dragon", "sunshine", "princess",
          "football", "fussball", "baseball", "admin", "master", "secret", "test", "casetrainer",
          "trainer", "deutschland", "deutsch", "german")
LOOKALIKES = str.maketrans("013457@$!", "oieastasi")  # P4ssw0rt is read as passwort
log = logging.getLogger("case_trainer.passwords")


def least(role="user"):
    """How long a new password has to be for this role."""
    return LONG if role == "user" else LONG_FOR_ADMINS


@lru_cache(maxsize=1)
def words():
    """The German words for "Suggest a password": easy to spell, no umlauts."""
    return WORDS_FILE.read_text(encoding="utf-8").split()


def _without_rows(text):
    """The text without pieces of the alphabet, number rows or keyboard rows (either way round)."""
    for row in ROWS:
        for line in (row, row[::-1]):
            for size in range(len(line), 3, -1):
                for start in range(len(line) - size + 1):
                    text = text.replace(line[start:start + size], "")
    return text


def _letters(text):
    """How many letters the text has."""
    return sum(char.isalpha() for char in text)


def easy(password, names=()):
    """Why a password is easy to guess, or None. ``names``: the username, the e-mail address."""
    text = password.lower()
    if len(set(text)) < 6 or text in (text + text)[1:-1]:
        return "That repeats itself too much. Use a few different words."
    if len(_without_rows(text)) < 6:
        return "Rows of letters or numbers are guessed first. Use a few different words."
    for name in (name.lower() for name in names if name and len(name) > 2):
        if name in text and _letters(text.replace(name, "")) < 5:
            return "Your name or e-mail address is most of this password. Use other words."
    rest = text.translate(LOOKALIKES)
    for word in COMMON:
        rest = rest.replace(word, "")
    if _letters(rest) < 5 and rest != text.translate(LOOKALIKES):
        return "Very common words are guessed first. Use a few unusual ones."
    return None


def _leaked_hashes(start):
    """The lines of the list for the first five characters of a hash: ``REST:COUNT``."""
    request = urllib.request.Request(LEAKED + start, headers={
        "User-Agent": "CaseTrainer-website", "Add-Padding": "true"})  # hides the list's length
    with urllib.request.urlopen(request, timeout=TIMEOUT) as reply:
        return reply.read().decode("ascii").splitlines()


def leaked(password):
    """True if the password is on the list of leaked ones. If the list cannot be reached this is
    False: a new user should not have to wait for somebody else's server."""
    digest = hashlib.sha1(password.encode(), usedforsecurity=False).hexdigest().upper()
    try:
        lines = _leaked_hashes(digest[:5])
    except (OSError, ValueError) as error:  # URLError and timeouts are OSErrors
        log.warning("The list of leaked passwords could not be read: %s", type(error).__name__)
        return False
    counts = dict(line.strip().split(":", 1) for line in lines if ":" in line)
    return counts.get(digest[5:], "0") != "0"  # the padding has the count 0


def problem(account, password):
    """Why a new password is not acceptable, or None. ``account``: username, email and role."""
    size, role = least(account["role"]), account["role"]
    if len(password) < size:
        return (f"Use at least {size} characters" + (" for an admin account" if role != "user"
                else "") + ". A few words in a row are fine.")
    if len(password) > MOST:
        return f"Use at most {MOST} characters."
    reason = easy(password, (account["username"], account["email"],
                             (account["email"] or "").split("@")[0]))
    if reason is None and leaked(password):
        reason = ("This password is on a list of leaked passwords, so it is one of the first to be "
                  "tried. Please choose another one.")
    return reason
