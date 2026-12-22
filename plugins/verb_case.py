"""Verb-government quiz: which case does the object of a verb take?"""
from casetrainer import aloud
from casetrainer.core import Quiz, register

CASE_ALIASES = {
    "akk": "Akkusativ", "akkusativ": "Akkusativ", "a": "Akkusativ",
    "dat": "Dativ", "dativ": "Dativ", "d": "Dativ",
    "gen": "Genitiv", "genitiv": "Genitiv", "g": "Genitiv",
    "nom": "Nominativ", "nominativ": "Nominativ", "n": "Nominativ",
}


def full_case(text):
    """Return the full case name for an abbreviation such as ``dat``."""
    cleaned = text.strip().lower()
    return CASE_ALIASES.get(cleaned, text.strip())


@register
class VerbCaseQuiz(Quiz):
    """Which case follows this verb (for the person or thing it acts on)?

    Line format: ``verb | case | level | English | example sentence``. Answers are
    abbreviations (akk / dat / gen / nom); ``akk/dat`` accepts either. Each question
    is tagged with its case, so the statistics show which case is hardest.
    """

    say_early = True
    type_id = "verb_case"
    type_name = "Verb -> Case"
    instructions = "Which case follows this verb? (akk / dat / nom)"
    default_fields = "prompt,answer,level,hint,note"

    def parse(self, line):
        """Parse the line and tag the question with its (first) case."""
        question = super().parse(line)
        question["tags"]["case"] = full_case(question["answer"].split("/")[0])
        return question

    def choices(self, question):
        """The cases as buttons (Genitiv only where the quiz asks for it)."""
        names = ["Nominativ", "Akkusativ", "Dativ"]
        if self.uses_genitive or "Genitiv" in self.answer_text(question):
            names.append("Genitiv")
        return [(name, name) for name in names]

    @property
    def uses_genitive(self):
        """True when any verb of this quiz takes the genitive."""
        return any(question["tags"].get("case") == "Genitiv" for question in self.questions)

    def n_inputs(self, _question):
        """One box for the case."""
        return 1

    def say(self, question):
        """The verb; its case is not in it."""
        return aloud.plain(question["prompt"])

    def check(self, question, given):
        """Accept the case by its abbreviation or its full name."""
        expected = {full_case(option) for option in question["answer"].split("/")}
        return full_case(given[0]) in expected

    def answer_text(self, question):
        """Show the full case names."""
        return " / ".join(full_case(option) for option in question["answer"].split("/"))
