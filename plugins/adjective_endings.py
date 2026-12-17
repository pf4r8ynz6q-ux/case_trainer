"""Adjective-ending quiz plugin: type the ending (or the whole adjective)."""
import re

from casetrainer.core import Quiz, register

STEM_BEFORE_BLANK = re.compile(r"(\w+)___")


@register
class AdjectiveEndingQuiz(Quiz):
    """Fill in the adjective ending (weak, mixed or strong declension)."""

    type_id = "adj_ending"
    type_name = "Adjective endings"
    instructions = "Type the missing ending (typing the whole adjective also works):"
    default_fields = "prompt,answer,declension,case,gender,hint,note"

    def parse(self, line):
        """Parse a question and add the ending itself as a KPI tag."""
        question = super().parse(line)
        question["tags"]["ending"] = "-" + question["answer"].split("/")[0]
        return question

    def check(self, question, given):
        """Accept the bare ending or the complete adjective (stem + ending)."""
        typed = self.norm(given[0])
        options = {self.norm(opt) for opt in question["answer"].split("/")}
        if typed in options:
            return True
        match = STEM_BEFORE_BLANK.search(question["prompt"])
        if not match:
            return False
        stem = self.norm(match.group(1))
        return typed.startswith(stem) and typed[len(stem):] in options

    def answer_text(self, question):
        """Show the ending plus the complete adjective."""
        ending = question["answer"].split("/")[0]
        match = STEM_BEFORE_BLANK.search(question["prompt"])
        full = f"   ({match.group(1)}{ending})" if match else ""
        return f"-{ending}{full}"
