"""The quizzes the site offers: discovered once; only mixed quizzes are rebuilt for a round."""
from functools import lru_cache

from casetrainer import core


@lru_cache(maxsize=None)
def _load_plugins_once():
    """Register the quiz types of the plugins folder (the first call does it, later ones not)."""
    core.load_plugins()


class Catalog:
    """All quizzes of the configured language.

    ``quizzes`` are shared, read-only instances used for menus, statistics and rounds. Mixed
    quizzes change themselves when they draw questions, so ``load`` gives them a fresh one.
    """

    def __init__(self, cfg):
        """Load the plugins (once per process) and discover the content files."""
        _load_plugins_once()
        self.cfg = cfg
        self.quizzes, self.errors = core.shared_quizzes(cfg)  # the same parse the mixes use
        self.by_id = {quiz.id: quiz for quiz in self.quizzes}
        self.folder = core.BASE / cfg.content_dir / cfg.lang
        self.renames = core.read_renames(cfg)  # for results saved under an older name

    def find(self, quiz_id):
        """The shared quiz of that name (or the one that replaced it), else None."""
        return self.by_id.get(quiz_id) or self.by_id.get(self.renames.get(quiz_id))

    def load(self, quiz_id):
        """The quiz for a round, or None for an unknown id. Quizzes that keep per-round state
        (mixed practice draws its own questions) get a fresh instance; all others are only
        read during a round, so the shared one is used instead of parsing the file again."""
        shared = self.find(quiz_id)
        if shared is None:
            return None
        if type(shared).round_state is core.Quiz.round_state:  # no state of its own
            return shared
        return type(shared)(self.folder / f"{shared.id}.ini", self.cfg)

    def review_quiz(self):
        """The 'due for review' mix, if the content has one."""
        return next((quiz for quiz in self.quizzes if getattr(quiz, "due_only", False)), None)
