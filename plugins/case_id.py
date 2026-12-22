"""Quiz plugin for identifying grammatical cases from sentence phrases."""
from casetrainer import aloud
from casetrainer.core import Quiz, register

CASE_MAPPINGS = (
    ("Nominativ", "nom n"),
    ("Akkusativ", "akk a"),
    ("Dativ", "dat d"),
    ("Genitiv", "gen g"),
)
ALIASES = {}
for full_name, short_names in CASE_MAPPINGS:
    for alias in [full_name.lower()] + short_names.split():
        ALIASES[alias] = full_name


@register
class CaseID(Quiz):
    """Which case is the [bracketed] phrase in? Answer: nom / akk / dat / gen (or full name)."""

    say_early = True
    type_id = "case_id"
    type_name = "Identify the case"
    instructions = "Which case is the [bracketed] phrase?  (nom / akk / dat / gen)"

    def parse(self, line):
        """Parse question line and normalize the target case answer."""
        question = super().parse(line)
        question["answer"] = ALIASES[question["answer"].strip().lower()]
        question["tags"]["case"] = question["answer"]
        return question

    def choices(self, _question):
        """The four cases as buttons."""
        return [(name, name) for name, _short in CASE_MAPPINGS]

    def n_inputs(self, _question):
        """Return the number of input fields required (always 1 for case ID)."""
        return 1

    def say(self, question):
        """The whole sentence; the case is not in it."""
        return aloud.plain(question["prompt"])

    def check(self, question, given):
        """Validate the submitted answer against accepted case aliases."""
        return ALIASES.get(given[0].strip().lower()) == question["answer"]
