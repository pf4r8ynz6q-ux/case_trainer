"""Sentence-combining plugin: join two sentences with the given connector."""
import re

from casetrainer import aloud
from casetrainer.core import Quiz, register

PUNCTUATION = re.compile(r"[.,;:!?]")


@register
class SentenceCombine(Quiz):
    """Type the combined sentence; every accepted word order is listed after ``~~``.

    Line format: ``Sentence one. Sentence two. (connector) | accepted ~~ accepted | topic |
    level | English | note``. Punctuation and capital letters are not checked.
    """

    type_id = "combine"
    type_name = "Combine sentences"
    instructions = "Join the sentences with the word in brackets and type the new sentence:"
    default_fields = "prompt,answer,connector,level,hint,note"
    entry_width = 44

    def n_inputs(self, _question):
        """One box for the whole sentence."""
        return 1

    def norm(self, text):
        """Ignore punctuation in addition to the usual case and umlaut settings."""
        return super().norm(PUNCTUATION.sub("", text))

    def check(self, question, given):
        """Accept any of the listed sentences."""
        typed = self.norm(given[0])
        return typed in {self.norm(variant) for variant in question["answer"].split("~~")}

    def say(self, question):
        """The right sentence."""
        return aloud.sentence(question["answer"])

    def answer_text(self, question):
        """Show every accepted sentence."""
        return "   or   ".join(variant.strip() for variant in question["answer"].split("~~"))
