"""Listening: the browser reads a German sentence aloud and you type what you hear."""
import re

from casetrainer.core import Quiz, register

PUNCTUATION = re.compile(r"[.,;:!?–\-]")


@register
class DictationQuiz(Quiz):
    """Hear a sentence (the website speaks it with the device's German voice), type it.

    Line format: ``German sentence | level | English | note``. Punctuation is not checked,
    and capital letters only if Case_Sensitive is on. The sentence never appears on the page
    before it is answered: the website fetches it separately when the play button is pressed.
    The desktop app has no voice, so it leaves these quizzes out (``web_only``).
    """

    type_id = "dictation"
    type_name = "Listening (dictation)"
    instructions = "Press play, listen, and type the sentence you hear:"
    default_fields = "answer,level,hint,note"
    entry_width = 44
    web_only = True

    def parse(self, line):
        """The sentence is the answer; the prompt is a neutral label that stays unique."""
        parts = [part.strip() for part in line.split("|")]
        parts += [""] * (len(self.fields) - len(parts))
        row = dict(zip(self.fields, parts))
        sentence = row.pop("answer")
        return {
            "prompt": f"Dictation: {sentence}",  # the history key; never shown before answering
            "answer": sentence,
            "hint": row.pop("hint", ""),
            "note": row.pop("note", ""),
            "tags": {key: val for key, val in row.items() if val},
        }

    def display(self, question):
        """No text to read: only how long the sentence is."""
        return f"🔊  A sentence of {len(self.spoken(question).split())} words"

    def spoken(self, question):
        """The text the website reads aloud (the first way of writing it)."""
        return question["answer"].split(" / ")[0]

    def say(self, question):
        """The sentence, for the results (the question has its own play button)."""
        return self.spoken(question)

    def n_inputs(self, _question):
        """One box for the whole sentence."""
        return 1

    def norm(self, text):
        """Ignore punctuation, as well as the usual case and umlaut settings."""
        return super().norm(PUNCTUATION.sub(" ", text))

    def check(self, question, given):
        """The typed sentence matches (or one of the alternatives written with / ... /)."""
        return self.norm(given[0]) in {self.norm(alt) for alt in question["answer"].split(" / ")}
