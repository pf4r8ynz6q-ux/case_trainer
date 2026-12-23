"""Word-order quiz plugin: unscramble chunks and type the correct sentence."""
import random
import re

from casetrainer.core import register
from casetrainer.sentences import MARK, SentenceQuiz, orders

CHUNK_MARK = re.compile(r"\s*/\s*")
EDGE_PUNCTUATION = ".,;:!?"
SEPARATOR = "   /   "


@register
class WordOrderQuiz(SentenceQuiz):
    """Chunks are shown scrambled; the learner types the sentence in the right order.

    Line format: ``chunk / chunk / chunk | structure | hint | note``. Chunk marks
    (``/``) are removed to build the sentence. Alternative orders: ``a b ~~ a c``;
    ``~~ + c a b`` counts as well but is not shown in the solution.
    """

    type_id = "word_order"
    type_name = "Word order"
    instructions = "Put the pieces in the right order and type the full sentence:"
    default_fields = "answer,structure,hint,note"

    def parse(self, line):
        """Build prompt, answer and chunk list from the chunk-marked sentence."""
        parts = [part.strip() for part in line.split("|")]
        parts += [""] * (len(self.fields) - len(parts))
        row = dict(zip(self.fields, parts))
        chunked, also = orders(row.pop("answer"))
        sentences = [CHUNK_MARK.sub(" ", alt) for alt in chunked]
        return {
            "prompt": sentences[0],
            "answer": f" {MARK} ".join(sentences),
            "also": [CHUNK_MARK.sub(" ", alt) for alt in also],
            "hint": row.pop("hint", ""),
            "note": row.pop("note", ""),
            "tags": {key: val for key, val in row.items() if val},
            "chunks": [chunk.strip() for chunk in chunked[0].split("/") if chunk.strip()],
        }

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
