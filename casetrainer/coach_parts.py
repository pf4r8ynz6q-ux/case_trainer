"""Pieces the explanations are built from (``coach.py`` and ``coach_b2.py``)."""
import re
from typing import NamedTuple

FOLD = str.maketrans({"ä": "a", "ö": "o", "ü": "u"})
ENDS = ".,;:!?"


class Reason(NamedTuple):
    """What to tell the learner; ``close`` = nearly right (spelling, umlaut, article)."""

    text: str
    close: bool = False


class Blank(NamedTuple):
    """One blank: what was typed, what is accepted, and what the quiz knows about it."""

    typed: str
    options: tuple
    tags: dict
    prompt: str

    @property
    def right(self):
        """The first accepted answer."""
        return self.options[0]


# ---------- small helpers ----------
def join(words, last="and"):
    """'a', 'a and b', 'a, b and c'."""
    words = list(words)
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} {last} {words[-1]}"


def plain(text):
    """Lower case, umlauts typed as ae / oe / ue stay as they are, single spaces."""
    return " ".join(text.split()).strip(ENDS).lower()


def words_of(text):
    """The words of a sentence without punctuation."""
    return [word for word in re.sub(r"[.,;:!?]", " ", text).split() if word]


def distance(first, second):
    """How many letters differ (a swap of two neighbours counts as one)."""
    before, row = [], list(range(len(second) + 1))
    for i, char in enumerate(first, 1):
        new = [i]
        for j, other in enumerate(second, 1):
            cost = min(row[j] + 1, new[j - 1] + 1, row[j - 1] + (char != other))
            if before and i > 1 and j > 1 and char == second[j - 2] and first[i - 2] == other:
                cost = min(cost, before[j - 2] + 1)
            new.append(cost)
        before, row = row, new
    return row[-1]
