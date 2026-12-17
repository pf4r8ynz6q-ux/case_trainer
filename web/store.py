"""What the website keeps per user: quiz history (the desktop ``History`` on the database)."""
from casetrainer import core


class UserHistory(core.History):
    """The desktop ``History`` (spaced repetition, weak spots, stats) backed by the database.

    Every analysis method is inherited unchanged; only loading and saving differ.
    """

    def __init__(self, learning, user_id):  # pylint: disable=super-init-not-called
        """Load all runs of one user."""
        self.learning = learning
        self.user_id = user_id
        self.path = None
        self.inserted = []  # database ids of the runs added through this object
        self.data = learning.runs_of(user_id)

    def add(self, quiz, lang, items, derived=False):
        """Record a finished round and store it in the database."""
        super().add(quiz, lang, items, derived)
        run = self.data[-1]
        run["id"] = self.learning.add_run(self.user_id, run, derived)
        self.inserted.append(run["id"])

    def save(self):
        """Nothing to do: every run is written to the database as it is added."""

    def clear(self):
        """Delete this user's whole history."""
        self.learning.clear_runs(self.user_id)
        self.data = []
