"""Word-order quiz plugin: unscramble chunks and type the correct sentence."""
import random
import re

from casetrainer import aloud
from casetrainer.core import Quiz, register

CHUNK_MARK = re.compile(r"\s*/\s*")
PUNCTUATION = re.compile(r"[.,;:!?]")
EDGE_PUNCTUATION = ".,;:!?"
SEPARATOR = "   /   "


@register
class WordOrderQuiz(Quiz):
    """Chunks are shown scrambled; the learner types the sentence in the right order.

    Line format: ``chunk / chunk / chunk | structure | hint | note``. Chunk marks
    (``/``) are removed to build the sentence. Alternative orders: ``a b ~~ a c``.
    Punctuation and capitalisation are not checked.
    """

    type_id = "word_order"
    type_name = "Word order"
    instructions = "Put the pieces in the right order and type the full sentence:"
    default_fields = "answer,structure,hint,note"
    entry_width = 44

    def parse(self, line):
        """Build prompt, answer and chunk list from the chunk-marked sentence."""
        parts = [part.strip() for part in line.split("|")]
        parts += [""] * (len(self.fields) - len(parts))
        row = dict(zip(self.fields, parts))
        variants = [alt.strip() for alt in row.pop("answer").split("~~")]
        sentences = [CHUNK_MARK.sub(" ", alt) for alt in variants]
        return {
            "prompt": sentences[0],
            "answer": " ~~ ".join(sentences),
            "hint": row.pop("hint", ""),
            "note": row.pop("note", ""),
            "tags": {key: val for key, val in row.items() if val},
            "chunks": [chunk.strip() for chunk in variants[0].split("/") if chunk.strip()],
        }

    def n_inputs(self, question):
        """One entry box for the whole sentence."""
        return 1

    def display(self, question):
        """Show the chunks in a fresh random order (never the original order)."""
        chunks = list(question["chunks"])
        for _ in range(10):
            random.shuffle(chunks)
            if chunks != question["chunks"]:
                break
        return SEPARATOR.join(chunk.strip(EDGE_PUNCTUATION) for chunk in chunks)

    def tiles(self, _question, shown):
        """The pieces in the order they are shown, to tap into a sentence."""
        return shown.split(SEPARATOR)

    def norm(self, text):
        """Ignore punctuation in addition to the usual case/umlaut settings."""
        return super().norm(PUNCTUATION.sub("", text))

    def check(self, question, given):
        """Match the typed sentence against every accepted variant."""
        typed = self.norm(given[0])
        return typed in {self.norm(alt) for alt in question["answer"].split("~~")}

    def say(self, question):
        """The right sentence."""
        return aloud.sentence(question["answer"])

    def answer_text(self, question):
        """Show accepted sentence(s) with a capital first letter."""
        variants = [alt.strip() for alt in question["answer"].split("~~")]
        shown = [alt[:1].upper() + alt[1:] for alt in variants]
        return "   or   ".join(shown)
