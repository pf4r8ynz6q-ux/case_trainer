"""Fill-in-the-blank quiz plugin."""
from casetrainer.core import Quiz, register


@register
class FillBlank(Quiz):
    """Quiz implementation for standard fill-in-the-blank exercises."""

    type_id = "fill_blank"
    type_name = "Fill in the blank"
    instructions = "Type the missing word(s):"
    default_fields = "prompt,answer,case,gender,tense,note"
