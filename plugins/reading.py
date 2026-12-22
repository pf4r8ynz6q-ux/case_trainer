"""Reading comprehension: a short text, then questions about it (richtig / falsch or a, b, c)."""
import random

from casetrainer import core
from casetrainer.core import Quiz, register

TRUE_FALSE = ("richtig", "falsch")
PER_ROUND = 3  # texts in one round


@register
class ReadingQuiz(Quiz):
    """Texts under ``[texts]`` (``t1 = ...``); questions refer to them by key.

    Question line: ``text key | question | answer | options | level | hint | note``.
    ``options`` are separated by ``;`` (for example ``im Park; im Kino; zu Hause``); empty
    means richtig / falsch. The answer is one of the options, which are shown in a new order
    in every round. A round takes a few whole texts and asks their questions in order; texts
    that were not read yet, or longest ago, come first.
    """

    say_early = True
    say_auto = False
    type_id = "reading"
    type_name = "Reading comprehension"
    instructions = "Read the text and answer the question:"
    default_fields = "text,question,answer,options,level,hint,note"
    prompt_big = False
    web_only = True  # the options are buttons; the desktop app has none

    def __init__(self, path, cfg):
        """Load the texts before the questions refer to them."""
        parser = core.read_ini(path)
        self.texts = dict(parser["texts"]) if parser.has_section("texts") else {}
        super().__init__(path, cfg)

    def parse(self, line):
        """A question tied to its text; the prompt (history key) is text key + question."""
        parts = [part.strip() for part in line.split("|")]
        parts += [""] * (len(self.fields) - len(parts))
        row = dict(zip(self.fields, parts))
        key = row.pop("text")
        options = [part.strip() for part in row.pop("options").split(";") if part.strip()]
        return {
            "prompt": f"{key}: {row.pop('question')}",
            "answer": row.pop("answer"),
            "hint": row.pop("hint", ""),
            "note": row.pop("note", ""),
            "tags": {key_: val for key_, val in row.items() if val},
            "text": key,
            "options": options or list(TRUE_FALSE),
        }

    def display(self, question):
        """The text, then the question."""
        asked = question["prompt"].split(": ", 1)[1]
        return f"{self.texts.get(question['text'], '')}\n\n{asked}"

    def say(self, question):
        """The text itself; it is on the page anyway."""
        return self.texts.get(question["text"], "")

    def choices(self, question):
        """The options as buttons."""
        return [(option, option) for option in question["options"]]

    def mixes_choices(self, question):
        """Shuffle a, b, c; richtig and falsch keep their places."""
        return len(question["options"]) > len(TRUE_FALSE)

    def n_inputs(self, _question):
        """One answer."""
        return 1

    def check(self, question, given):
        """The text of the option."""
        return self.norm(given[0]) == self.norm(question["answer"])

    def _last_read(self, history):
        """{text key: when a question about it was last answered}."""
        seen = {}
        for run in history.runs(self.id, self.cfg.lang) if history else ():
            for item in run["items"]:
                seen[item["q"].split(":", 1)[0]] = run["ts"]
        return seen

    def pick(self, only=None, history=None):
        """A few whole texts with their questions in order (a retry keeps what it is given)."""
        if only is not None:
            return sorted(only)
        keys = list(dict.fromkeys(question["text"] for question in self.questions))
        if self.cfg.shuffle:
            random.shuffle(keys)
        last = self._last_read(history)
        keys.sort(key=lambda key: last.get(key, ""))  # keeps the shuffled order of equals
        chosen = set(keys[:PER_ROUND])
        return [idx for idx, question in enumerate(self.questions) if question["text"] in chosen]
