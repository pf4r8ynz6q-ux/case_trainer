"""Window-free quiz engine shared by the desktop app and the website.

Nothing in here knows about Tkinter or Flask. A ``Round`` is one practice session:
it picks the questions, scores the first attempt, asks for a retype after a miss,
replays the misses once as an unscored "second chance", and can be saved to a plain
dict (``to_state``) and resumed later (``Round.from_state``), which is what the
website needs between two requests.
"""
import random
from dataclasses import dataclass

# Round phases
ANSWER, RETYPE, NEXT = 0, 1, 2  # answering, retyping a missed answer, ready for the next one

RETYPE_NOTE = "Now give the correct answer to lock it in."

# Menu grouping (shared by the desktop menu and the website)
LEVEL_ORDER = ("A1", "A2", "B1", "B2", "C1", "C2")
LEVEL_NAMES = {"A1": "A1 - Beginner", "A2": "A2 - Elementary", "B1": "B1 - Intermediate"}
DAILY = "Daily practice"
KINDS = {"vocab": "Vocabulary", "pairs": "Vocabulary", "dictation": "Listening and reading",
         "reading": "Listening and reading"}  # menu sections; everything else is grammar
OTHER = "Other"


def level_rank(level):
    """Sort key: Daily practice, then A1 < A2 < B1 ..., unknown levels, then Other."""
    if level == DAILY:
        return 0
    if level in LEVEL_ORDER:
        return 1 + LEVEL_ORDER.index(level)
    return 50 if level != OTHER else 99


@dataclass
class Feedback:
    """What to tell the learner after a check.

    ``headline`` is None when the old headline should stay (a failed retype);
    ``ok`` is True/False for right/wrong, ``detail`` is the small text under the headline.
    """

    ok: bool
    headline: str
    detail: str
    phase: int


class Round:  # pylint: disable=too-many-instance-attributes
    """One practice round on one quiz, independent of how it is displayed."""

    def __init__(self, quiz, cfg, order):
        """Start at the first of the already chosen question indices."""
        self.quiz = quiz
        self.cfg = cfg
        self.order = list(order)
        self.pos = 0
        self.items = []
        self.main_len = len(self.order)  # scored questions; second-chance ones come after
        self.missed = []
        self.phase = ANSWER
        self.seed = random.randrange(1_000_000)  # the order of shuffled answer buttons

    @classmethod
    def begin(cls, quiz, cfg, history=None, only=None):
        """Pick questions and start a round; None when there is nothing to practise."""
        order = quiz.pick(only, history)
        return cls(quiz, cfg, order) if order else None

    # --- what is on screen ---
    @property
    def question(self):
        """The question being shown (for a mix: already tagged with its source quiz)."""
        return self.quiz.questions[self.order[self.pos]]

    @property
    def second_chance(self):
        """True while replaying misses (these answers are practice only)."""
        return self.pos >= self.main_len

    def correct_so_far(self):
        """Number of right first attempts."""
        return sum(1 for item in self.items if item["ok"])

    def progress_text(self):
        """'Question 3 of 12 · 2 correct' or 'Second chance 1 of 4 · not scored'."""
        if not self.second_chance:
            return (f"Question {self.pos + 1} of {self.main_len}   ·   "
                    f"{self.correct_so_far()} correct")
        return (f"Second chance {self.pos - self.main_len + 1} of "
                f"{len(self.order) - self.main_len}   ·   not scored")

    def next_label(self):
        """Caption of the button that leaves a finished question ('Next' also when the misses
        are about to come back as second-chance questions)."""
        replay = self.pos + 1 == self.main_len and self.cfg.second_chance and self.missed
        return "Next" if self.pos + 1 < len(self.order) or replay else "Finish"

    def _choices(self):
        """The answer buttons; in quizzes that ask for it in an order of this round's own, which
        stays the same while the question is on screen."""
        found = self.quiz.choices(self.question)
        if found and self.quiz.mixes_choices(self.question):
            found = list(found)
            random.Random(f"{self.seed} {self.question['prompt']}").shuffle(found)
        return found

    def view(self):
        """Everything a page needs to show the question; never contains the answer."""
        quiz, question = self.quiz, self.question
        prompt = quiz.display(question)
        return {
            "title": quiz.title,
            "description": quiz.description,
            "progress": self.progress_text(),
            "position": self.pos,
            "total": len(self.order),
            "second_chance": self.second_chance,
            "instructions": quiz.instructions_for(question),
            "prompt": prompt,
            "choices": self._choices(),  # answer buttons (website), or None
            "tiles": quiz.tiles(question, prompt),  # pieces to tap into the answer, or None
            "pairs": quiz.pairs(question),  # words and meanings to match, or None
            "listen": quiz.spoken(question) is not None,  # a play button (dictation)
            "prompt_big": quiz.prompt_big,
            "hint": question.get("hint", "") if self.cfg.show_hint else "",
            "inputs": quiz.n_inputs(question),
            "width": quiz.entry_width_for(question),
        }

    # --- answering ---
    def grade(self, given, skipped=False):
        """Score the first attempt; after a miss the learner has to retype the answer."""
        quiz, question = self.quiz, self.question
        is_ok = False if skipped else quiz.check(question, given)
        if not self.second_chance:
            self.items.append({
                "q": question["prompt"],
                "ok": is_ok,
                "given": ", ".join(given),
                "a": quiz.answer_text(question),
                "tags": question["tags"],
            })
            if not is_ok:
                self.missed.append(self.order[self.pos])
        details = []
        if not is_ok:
            details.append(f"Your answer:  {', '.join(given).strip(', ') or '(nothing)'}")
        if self.cfg.show_note and question["note"]:
            details.append(question["note"])
        headline = "✓  Correct!" if is_ok else f"✗  Answer:  {quiz.answer_text(question)}"
        if is_ok or not self.cfg.retype:
            self.phase = NEXT
        else:
            self.phase = RETYPE
            details.append(RETYPE_NOTE)
        return Feedback(is_ok, headline, "\n".join(details), self.phase)

    def grade_retype(self, given):
        """After a miss the retyped answer must be right before moving on."""
        question = self.question
        if self.quiz.check(question, given):
            self.phase = NEXT
            return Feedback(
                True,
                f"✓  Got it:  {self.quiz.answer_text(question)}",
                question["note"] if self.cfg.show_note else "",
                NEXT,
            )
        return Feedback(
            False, "",
            "Not quite. Look at the answer above and give exactly that (or press Skip).",
            RETYPE,
        )

    def skip_retype(self):
        """Give up retyping; the question is finished."""
        self.phase = NEXT

    def advance(self):
        """Move to the next question; True while there is one, False when the round is over."""
        self.pos += 1
        if self.pos == self.main_len and self.cfg.second_chance and self.missed:
            self.order += list(dict.fromkeys(self.missed))
        self.phase = ANSWER
        return self.pos < len(self.order)

    @property
    def finished(self):
        """True once every scored and second-chance question has been dealt with."""
        return self.pos >= len(self.order)

    def record(self, history):
        """Save the scored answers in the history (mixes credit their source quizzes)."""
        self.quiz.record(history, self.cfg.lang, self.items)

    # --- saving and resuming (website) ---
    def to_state(self):
        """Plain dict (JSON-safe) that ``from_state`` turns back into this round."""
        return {
            "quiz": self.quiz.id, "order": self.order, "pos": self.pos,
            "main_len": self.main_len, "missed": self.missed, "phase": self.phase,
            "items": self.items, "extra": self.quiz.round_state(), "seed": self.seed,
        }

    @classmethod
    def from_state(cls, state, quiz, cfg):
        """Resume a saved round on a freshly loaded ``quiz``; None if its content changed."""
        if state.get("extra") is not None and not quiz.restore_round(state["extra"]):
            return None
        if any(idx >= len(quiz.questions) for idx in state["order"]):
            return None
        new = cls(quiz, cfg, state["order"])
        new.pos, new.main_len = state["pos"], state["main_len"]
        new.missed, new.phase, new.items = state["missed"], state["phase"], state["items"]
        new.seed = state.get("seed", 0)  # rounds saved before the options were shuffled
        return None if new.finished else new


# --- helpers for menus and the review buttons ---
def weak_indices(quiz, history, lang):
    """Indices of the questions whose most recent result was wrong."""
    weak = history.weak(quiz.id, lang)
    return [idx for idx, question in enumerate(quiz.questions) if question["prompt"] in weak]


def due_count(quizzes, history, lang):
    """How many answered questions are due for review today (vocabulary has its own)."""
    prompts = {
        quiz.id: {question["prompt"] for question in quiz.questions}
        for quiz in quizzes if quiz.type_id not in ("mix", "vocab")
    }
    return sum(1 for quiz_id, prompt in history.due(lang) if prompt in prompts.get(quiz_id, ()))


def menu_group(quiz):
    """(level, kind) shelf a quiz belongs on: mixes are 'Daily practice', the rest by level."""
    if quiz.type_id == "mix":
        return DAILY, ""
    return quiz.level or OTHER, KINDS.get(quiz.type_id, "Grammar and practice")
