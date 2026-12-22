"""Cloze plugin: a short paragraph with several blanks, one box per blank."""
from casetrainer.core import Quiz, register

MAX_PER_ROUND = 3


@register
class ClozeQuiz(Quiz):
    """A short text with numbered blanks ``___``; answers are comma-separated.

    Line format: ``text with ___ blanks | a1,a2,... | topic | level | hint | note``.
    Use ``/`` inside one answer for alternatives. Texts are long, so a round holds at
    most three of them, and they are left out of mixed practice.
    """

    type_id = "cloze"
    type_name = "Cloze text"
    instructions = "Fill in every numbered blank (Tab moves to the next box):"
    default_fields = "prompt,answer,topic,level,hint,note"
    entry_width = 12
    say_auto = False  # a whole text: only when the speaker button is tapped
    hint_label = "Clue"  # not a translation: what some of the blanks are about
    prompt_big = False

    def pick(self, only=None, history=None):
        """Limit a normal round to a few paragraphs; a retry keeps every missed one."""
        indices = super().pick(only, history)
        return indices if only is not None else indices[:MAX_PER_ROUND]
