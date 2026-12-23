"""Vocabulary plugin: typed flashcards with Leitner-style spaced repetition."""
import random
from datetime import datetime, timedelta

from casetrainer import core
from casetrainer.core import Quiz, register

ARTICLE_GENDER = {"der": "masculine", "die": "feminine", "das": "neuter"}
MAX_DEPTH = 6  # how many "complete" decks may include one another in a row
RARE_PLURAL = "~"  # plural column: a plural exists (DWDS lists one) but is hardly ever used
PLURAL_FORM = "pl"  # plural column: the card itself is a plural (die Eltern, die Nachrichten)


@register
class VocabularyQuiz(Quiz):
    """English prompt, German answer. Rounds favour words that are due for review.

    Line format: ``english | german | plural | theme | level | note | also`` (plural ``-`` =
    none, ``~`` = hardly ever used, ``pl`` = the card is itself a plural). Nouns are
    written with their article (``der Bahnhof``); the article is part of the answer.
    ``also`` lists other correct words, split by ``/``: they count as right, and the
    explanation then shows the usual word next to them.
    Box state is replayed from history.json, so no extra save file is needed, and it is
    shared by every vocabulary deck: a word learned in a small starter deck counts in the
    bigger ones too (cards are matched by their English prompt).

    A deck can pull in other decks with ``include = file_stem, file_stem`` under
    ``[quiz]`` (stems of .ini files in the same language folder). That is how the
    cumulative "complete" decks are built: more words at every level.
    """

    type_id = "vocab"
    type_name = "Vocabulary (spaced repetition)"
    instructions = "Type the German word (nouns with their article: der / die / das):"
    default_fields = "prompt,answer,plural,theme,level,note,also"
    entry_width = 28
    deck_ids = set()  # ids of every vocabulary deck loaded, used to share progress

    def __init__(self, path, cfg, _depth=0):
        """Load the deck, then append the cards of any included decks (no duplicates)."""
        super().__init__(path, cfg)
        VocabularyQuiz.deck_ids.add(self.id)
        stems = core.read_ini(path).get("quiz", "include", fallback="")
        self.cumulative = bool(stems.strip())  # "complete" decks only repeat other decks' cards
        seen = {question["prompt"] for question in self.questions}
        folder = core.BASE / cfg.content_dir / cfg.lang
        for stem in (part.strip() for part in stems.split(",") if part.strip()):
            if _depth >= MAX_DEPTH:
                break
            other = VocabularyQuiz(folder / f"{stem}.ini", cfg, _depth + 1)
            for question in other.questions:
                if question["prompt"] not in seen:
                    seen.add(question["prompt"])
                    self.questions.append(question)

    def parse(self, line):
        """Parse a card; the plural goes into the note and the article gives a gender tag."""
        question = super().parse(line)
        plural = question["tags"].pop("plural", "")
        also = [word.strip() for word in question["tags"].pop("also", "").split("/")]
        question["also"] = [word for word in also if word]
        words = question["answer"].split()
        if words and words[0].lower() in ARTICLE_GENDER:
            question["tags"]["gender"] = ARTICLE_GENDER[words[0].lower()]
        extra = ""
        if plural == "-":
            extra = "No plural"
        elif plural == RARE_PLURAL:
            extra = "Hardly ever used in the plural"
        elif plural == PLURAL_FORM:
            extra = ""  # the card is already the plural; its note says so
        elif plural:
            extra = f"Plural: {plural}"
        if question["also"]:
            extra = " | ".join(part for part in (
                f"{question['answer']}, also: {', '.join(question['also'])}", extra) if part)
        question["note"] = " | ".join(part for part in (extra, question["note"]) if part)
        return question

    def check(self, question, given):
        """The word of the card, or another word that is just as correct."""
        return (super().check(question, given)
                or self.norm(given[0]) in {self.norm(word) for word in question["also"]})

    def _states(self, history=None):
        """Replay the history (all vocab decks) into {prompt: (Leitner box, due again)}."""
        if history is None:
            history = core.History(core.BASE / self.cfg.history_file)
        state = {}
        for run in history.data:
            if run.get("quiz") not in VocabularyQuiz.deck_ids or run.get("lang") != self.cfg.lang:
                continue
            seen = datetime.fromisoformat(run["ts"])
            for item in run["items"]:
                box = core.next_box(state.get(item["q"], (1, seen))[0], item)
                state[item["q"]] = (box, seen + timedelta(days=core.days_to_wait(box, item)))
        return state

    def say(self, question):
        """The German word with its article."""
        return question["answer"]

    def pick(self, only=None, history=None):
        """Pick due reviews first (weakest box first), then new words, then the rest."""
        if only is not None:
            return super().pick(only, history)
        state = self._states(history)
        now = datetime.now()

        def rank(idx):
            # Tier 0: seen before and due again; tier 1: never seen; tier 2: not due yet
            box, due = state.get(self.questions[idx]["prompt"], (1, None))
            if due is None:
                tier = 1
            elif now >= due:
                tier = 0
            else:
                tier = 2
            return (tier, box, random.random())

        chosen = sorted(range(len(self.questions)), key=rank)[: self.cfg.questions_per_round]
        if self.cfg.shuffle:
            random.shuffle(chosen)
        return chosen

    def kpis(self, items, history=None):
        """Add a 'words well known' row (Leitner box 4-5) to the usual tag KPIs."""
        result = super().kpis(items)
        state = self._states(history)
        known = sum(1 for q in self.questions if state.get(q["prompt"], (1, None))[0] >= 4)
        result["Words well known (box 4-5)"] = [known, len(self.questions)]
        return result
