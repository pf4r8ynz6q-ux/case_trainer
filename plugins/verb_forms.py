"""Verb-form quiz plugin: conjugate a verb for a given person and tense."""
import re

from casetrainer.core import Quiz, register

LEADING_PRONOUN = re.compile(r"^(ich|du|er|sie|es|wir|ihr|man)\s+", re.IGNORECASE)


@register
class VerbFormQuiz(Quiz):
    """Type the conjugated form, e.g. 'gehen - er - Perfekt' -> 'ist gegangen'."""

    type_id = "verb_forms"
    type_name = "Verb forms"
    instructions = (
        "Type the verb form. Perfekt / Plusquamperfekt: include the auxiliary (ist gegangen)."
    )
    default_fields = "prompt,answer,tense,kind,hint,note"

    def check(self, question, given):
        """Ignore an optional leading pronoun ('er ging' counts as 'ging')."""
        return super().check(question, [LEADING_PRONOUN.sub("", given[0].strip())])
