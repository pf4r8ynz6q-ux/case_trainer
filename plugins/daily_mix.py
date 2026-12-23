"""Mixed-practice plugin: one round built from what is due and weak across all quizzes."""
import random

from casetrainer import core
from casetrainer.core import Quiz, register
from casetrainer.engine import level_rank

# a mix of mixes makes no sense; texts are too long; listening and matching are their own games
NEVER_MIXED = {"mix", "cloze", "reading", "dictation", "pairs"}


@register
class DailyMix(Quiz):  # pylint: disable=too-many-instance-attributes
    """Draw questions from all other quizzes; what is due for review comes first.

    Options under ``[quiz]`` in the .ini file (all optional):
    ``exclude_types`` comma list of quiz types to leave out (for example ``vocab``),
    ``levels`` comma list of levels to draw from (for example ``B1``),
    ``due_only`` ``true`` = only questions that are due for review (spaced repetition),
    ``max_per_quiz`` most questions taken from one quiz (default 4),
    ``size`` questions per round (default: Questions_Per_Round from cfg.ini),
    ``vocab_setting`` ``true`` = vocabulary only if the learner switched it on
    (``Mix_Vocabulary`` in cfg.ini; on the website a switch in the settings).

    Fill order: due questions (lowest Leitner box first), then other weak spots, then
    other questions from quizzes you have already practiced, then (only if still short)
    questions from quizzes you have not tried yet. Of these, levels above the highest one you
    have practiced come last, the easiest first, so that a beginner does not meet B2.
    Every answer is also recorded under its own quiz, so weak spots and vocabulary
    boxes keep up to date.
    """

    type_id = "mix"
    type_name = "Mixed practice"

    def __init__(self, path, cfg):
        """Read the mix options; the questions are drawn fresh for every round."""
        super().__init__(path, cfg)
        options = core.read_ini(path)
        listed = options.get("quiz", "exclude_types", fallback="")
        self.excluded = NEVER_MIXED | {name.strip() for name in listed.split(",") if name.strip()}
        listed_levels = options.get("quiz", "levels", fallback="")
        self.levels = {name.strip() for name in listed_levels.split(",") if name.strip()}
        self.vocab_setting = options.getboolean("quiz", "vocab_setting", fallback=False)
        if self.vocab_setting:
            self.use_vocab(cfg.mix_vocab)
        self.due_only = options.get("quiz", "due_only", fallback="false").strip().lower() in (
            "1", "true", "yes", "on")
        self.empty_message = (
            "Nothing is due for review right now. Come back later or play a mixed round."
            if self.due_only else "No questions are available for this mix."
        )
        self.max_per_quiz = int(options.get("quiz", "max_per_quiz", fallback="4"))
        self.size = int(options.get("quiz", "size", fallback=str(cfg.questions_per_round)))
        self.questions = []
        self.sources = {}

    def use_vocab(self, switch):
        """Draw vocabulary cards too, or leave them out."""
        self.excluded = self.excluded - {"vocab"} if switch else self.excluded | {"vocab"}

    # --- drawing a round ---
    def _sources(self):
        """Return {label: quiz} for every deck this mix may draw from (read-only, shared)."""
        quizzes, _errors = core.shared_quizzes(self.cfg)
        quizzes = [quiz for quiz in quizzes if quiz.type_id not in self.excluded
                   and (not self.levels or quiz.level in self.levels)]
        quizzes.sort(key=lambda quiz: len(quiz.questions))  # small decks before "complete" decks
        labels = {}
        for quiz in quizzes:
            label = quiz.title if quiz.title not in labels else f"{quiz.title} ({quiz.id})"
            labels[label] = quiz
        return labels

    def _weak_keys(self, history, quizzes):
        """Keys of questions that were answered wrongly most recently."""
        keys = set()
        for quiz in quizzes:
            weak_prompts = history.weak(quiz.id, self.cfg.lang)
            keys |= {self._key(quiz, q) for q in quiz.questions if q["prompt"] in weak_prompts}
        return keys

    def _pool(self, history=None):
        """Return (due, weak, practiced, untried) lists of (label, quiz, question)."""
        if history is None:
            history = core.History(core.BASE / self.cfg.history_file)
        self.sources = labels = self._sources()
        due_state = history.due(self.cfg.lang)
        weak_keys = self._weak_keys(history, labels.values())
        tiers = {"due": [], "weak": [], "practiced": [], "untried": []}
        seen = set()
        for label, quiz in labels.items():
            tried = bool(history.runs(quiz.id, self.cfg.lang))
            for question in quiz.questions:
                key = self._key(quiz, question)
                if key in seen:
                    continue
                seen.add(key)
                entry = due_state.get((quiz.id, question["prompt"]))
                if entry and quiz.type_id != "vocab":  # vocabulary has its own scheduler
                    tiers["due"].append((entry["box"], entry["due"], random.random(),
                                         label, quiz, question))
                    continue
                tier = "weak" if key in weak_keys else "practiced" if tried else "untried"
                tiers[tier].append((label, quiz, question))
        tiers["due"].sort(key=lambda row: row[:3])
        return ([row[3:] for row in tiers["due"]], tiers["weak"],
                tiers["practiced"], tiers["untried"])

    @staticmethod
    def _by_level(untried, practiced):
        """Untried questions in groups: up to the highest level practiced, then level by level."""
        reach = max((level_rank(entry[1].level) for entry in practiced), default=0)
        ranks = {quiz.id: max(level_rank(quiz.level), reach) for _label, quiz, _q in untried}
        return [[entry for entry in untried if ranks[entry[1].id] == rank]
                for rank in sorted(set(ranks.values()))]

    @staticmethod
    def _key(quiz, question):
        """Identity of a question across decks that contain the same card."""
        return (quiz.type_id, question["prompt"], question["answer"])

    def _choose(self, groups):
        """Fill the round from the tiers in priority order, capping each source deck."""
        chosen, taken = [], {}
        for relax_cap in (False, True):
            for group in groups:
                for entry in list(group):
                    label = entry[0]
                    if len(chosen) >= self.size:
                        break
                    if not relax_cap and taken.get(label, 0) >= self.max_per_quiz:
                        continue
                    group.remove(entry)
                    chosen.append(entry)
                    taken[label] = taken.get(label, 0) + 1
        return chosen

    def pick(self, only=None, history=None):
        """Draw a new round, or replay the given indices of the last draw."""
        if only is not None:
            return list(only)
        due, weak, practiced, untried = self._pool(history)
        groups = [due] if self.due_only else [due, weak, practiced,
                                              *self._by_level(untried, practiced)]
        for group in groups[1:]:
            random.shuffle(group)
        chosen = self._choose(groups)
        random.shuffle(chosen)
        self.questions = []
        for label, quiz, question in chosen:
            drawn = dict(question, tags=dict(question["tags"], source=label))
            drawn["_quiz"] = quiz
            self.questions.append(drawn)
        return list(range(len(self.questions)))

    # --- resuming a round (the website keeps rounds between requests) ---
    def round_state(self):
        """Which source quiz and prompt every drawn question came from."""
        return [[q["tags"]["source"], q["_quiz"].id, q["prompt"]] for q in self.questions]

    def restore_round(self, state):
        """Rebuild the drawn questions from ``round_state``; False if a source is gone."""
        by_id = {quiz.id: quiz for quiz in core.shared_quizzes(self.cfg)[0]}
        self.sources, self.questions = {}, []
        for label, quiz_id, prompt in state:
            quiz = by_id.get(quiz_id)
            question = next((q for q in quiz.questions if q["prompt"] == prompt), None) \
                if quiz else None
            if question is None:
                return False
            self.sources[label] = quiz
            drawn = dict(question, tags=dict(question["tags"], source=label))
            drawn["_quiz"] = quiz
            self.questions.append(drawn)
        return True

    # --- everything question-specific is handled by the quiz the question came from ---
    def instructions_for(self, question):
        """Source quiz name plus that quiz's own instruction line."""
        return f"[{question['tags']['source']}]  {question['_quiz'].instructions}"

    def entry_width_for(self, question):
        """Answer box width of the source quiz."""
        return question["_quiz"].entry_width

    def n_inputs(self, question):
        """Number of answer boxes of the source quiz."""
        return question["_quiz"].n_inputs(question)

    def display(self, question):
        """Prompt as the source quiz shows it."""
        return question["_quiz"].display(question)

    def choices(self, question):
        """Answer buttons of the source quiz, if it has any."""
        return question["_quiz"].choices(question)

    def mixes_choices(self, question):
        """Whether the source quiz wants its buttons shuffled."""
        return question["_quiz"].mixes_choices(question)

    def tiles(self, question, shown):
        """Tap-to-build pieces of the source quiz, if it has any."""
        return question["_quiz"].tiles(question, shown)

    def pairs(self, question):
        """Matching board of the source quiz, if it has one."""
        return question["_quiz"].pairs(question)

    def spoken(self, question):
        """Text to read aloud for the source quiz, if any."""
        return question["_quiz"].spoken(question)

    def check(self, question, given):
        """Check with the source quiz's rules."""
        return question["_quiz"].check(question, given)

    def answer_text(self, question):
        """Correct answer as the source quiz words it."""
        return question["_quiz"].answer_text(question)

    def record(self, history, lang, items):
        """Store the round under the mix and each answer under its source quiz."""
        history.add(self, lang, items, derived=True)
        grouped = {}
        for item in items:
            label = item["tags"].get("source")
            if label in self.sources:
                tags = {k: v for k, v in item["tags"].items() if k != "source"}
                plain = dict(item, tags=tags, mix=True)  # not a round on that quiz itself
                grouped.setdefault(label, []).append(plain)
        for label, group in grouped.items():
            history.add(self.sources[label], lang, group)
