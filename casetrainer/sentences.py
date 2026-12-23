"""Quizzes that are answered with one whole sentence, and the word orders they accept."""
import re

from casetrainer import aloud
from casetrainer.core import Quiz

PUNCTUATION = re.compile(r"[.,;:!?]")
MARK = "~~"


def orders(text):
    """``a ~~ b ~~ + c`` as ([a, b], [c]).

    A ``+`` marks an order that is correct but unusual, for example with the stress on another
    word: it counts when somebody types it, but the solution does not teach it.
    """
    shown, also = [], []
    for part in (part.strip() for part in text.split(MARK)):
        if part.startswith("+"):
            also.append(part[1:].strip())
        else:
            shown.append(part)
    return shown, also


class SentenceQuiz(Quiz):
    """One box for one sentence. Punctuation and capital letters are not checked."""

    entry_width = 44

    def n_inputs(self, _question):
        """One box for the whole sentence."""
        return 1

    def norm(self, text):
        """Ignore punctuation in addition to the usual case and umlaut settings."""
        return super().norm(PUNCTUATION.sub("", text))

    def check(self, question, given):
        """Any of the accepted sentences."""
        accepted = [*question["answer"].split(MARK), *question["also"]]
        return self.norm(given[0]) in {self.norm(sentence) for sentence in accepted}

    def say(self, question):
        """The right sentence."""
        return aloud.sentence(question["answer"])

    def answer_text(self, question):
        """The usual sentence or sentences, with a capital first letter."""
        shown = [sentence.strip() for sentence in question["answer"].split(MARK)]
        return "   or   ".join(sentence[:1].upper() + sentence[1:] for sentence in shown)
