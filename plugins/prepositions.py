"""Preposition-to-Case quiz plugin."""
from casetrainer import aloud
from casetrainer.core import Quiz, register

CASE_ALIASES = {
    "akk": "Akkusativ", "akkusativ": "Akkusativ", "a": "Akkusativ",
    "dat": "Dativ", "dativ": "Dativ", "d": "Dativ",
    "gen": "Genitiv", "genitiv": "Genitiv", "g": "Genitiv",
    "wechsel": "Wechselpräposition", "w": "Wechselpräposition",
    "nom": "Nominativ", "nominativ": "Nominativ", "n": "Nominativ",
}

@register
class PrepositionQuiz(Quiz):
    """Quiz testing the case governed by a preposition."""

    say_early = True
    type_id = "prep_case"
    type_name = "Preposition -> Case"
    instructions = "Which case does this preposition take? (akk / dat / gen / wechsel)"
    default_fields = "prompt,answer,hint,note"

    def choices(self, _question):
        """The four answers as buttons."""
        return [("Akkusativ", "Akkusativ"), ("Dativ", "Dativ"), ("Genitiv", "Genitiv"),
                ("Wechselpräposition", "Wechsel (Akk/Dat)")]

    def n_inputs(self, _question):
        """Return the number of input fields required (always 1 for case ID)."""
        return 1

    def say(self, question):
        """The preposition; its case is not in it."""
        return aloud.plain(question["prompt"])

    def check(self, question, given):
        """Validate the submitted answer against accepted case aliases."""
        expected_cases = [
            CASE_ALIASES.get(opt.strip().lower(), opt.strip())
            for opt in question["answer"].split("/")
        ]
        user_case = CASE_ALIASES.get(given[0].strip().lower(), given[0].strip())
        return user_case in expected_cases
