"""The quizzes the site offers: discovered once, instantiated fresh for every round."""
from functools import lru_cache

from casetrainer import core


@lru_cache(maxsize=None)
def _load_plugins_once():
    """Register the quiz types of the plugins folder (the first call does it, later ones not)."""
    core.load_plugins()


class Catalog:
    """All quizzes of the configured language.

    ``quizzes`` are shared, read-only instances used for menus and statistics. A round
    always works on its own instance from ``load`` because mixed quizzes change themselves
    when they draw questions.
    """

    def __init__(self, cfg):
        """Load the plugins (once per process) and discover the content files."""
        _load_plugins_once()
        self.cfg = cfg
        self.quizzes, self.errors = core.discover(cfg)
        self.by_id = {quiz.id: quiz for quiz in self.quizzes}
        self.folder = core.BASE / cfg.content_dir / cfg.lang

    def load(self, quiz_id):
        """A fresh instance of a quiz, or None for an unknown id."""
        shared = self.by_id.get(quiz_id)
        if shared is None:
            return None
        return type(shared)(self.folder / f"{quiz_id}.ini", self.cfg)

    def review_quiz(self):
        """The 'due for review' mix, if the content has one."""
        return next((quiz for quiz in self.quizzes if getattr(quiz, "due_only", False)), None)
