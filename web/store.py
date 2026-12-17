"""What the website keeps per user: quiz history and the round in progress."""
import json
from datetime import datetime

import core


class UserHistory(core.History):
    """The desktop ``History`` (spaced repetition, weak spots, stats) backed by SQLite.

    Every analysis method is inherited unchanged; only loading and saving differ.
    """

    def __init__(self, db, user_id):  # pylint: disable=super-init-not-called
        """Load all runs of one user."""
        self.db = db
        self.user_id = user_id
        self.path = None
        self.inserted = []  # database ids of the runs added through this object
        self.data = []
        for row in db.execute("SELECT * FROM runs WHERE user_id = ? ORDER BY id", (user_id,)):
            run = {"id": row["id"], "quiz": row["quiz"], "lang": row["lang"], "ts": row["ts"],
                   "score": row["score"], "total": row["total"], "items": json.loads(row["items"])}
            if row["derived"]:
                run["derived"] = True
            self.data.append(run)

    def add(self, quiz, lang, items, derived=False):
        """Record a finished round and store it in the database."""
        super().add(quiz, lang, items, derived)
        run = self.data[-1]
        cursor = self.db.execute(
            "INSERT INTO runs (user_id, quiz, lang, ts, score, total, derived, items) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (self.user_id, run["quiz"], lang, run["ts"], run["score"], run["total"],
             int(derived), json.dumps(items, ensure_ascii=False)),
        )
        run["id"] = cursor.lastrowid
        self.inserted.append(cursor.lastrowid)
        self.db.commit()

    def save(self):
        """Nothing to do: every run is written to the database as it is added."""

    def clear(self):
        """Delete this user's whole history."""
        self.db.execute("DELETE FROM runs WHERE user_id = ?", (self.user_id,))
        self.db.commit()
        self.data = []


def save_round(db, user_id, state):
    """Keep the round in progress (one per user; starting a new one replaces it)."""
    db.execute(
        "INSERT INTO rounds (user_id, state, updated) VALUES (?, ?, ?) "
        "ON CONFLICT(user_id) DO UPDATE SET state = excluded.state, updated = excluded.updated",
        (user_id, json.dumps(state, ensure_ascii=False), datetime.now().isoformat()),
    )
    db.commit()


def load_round(db, user_id):
    """The saved round state of a user, or None."""
    row = db.execute("SELECT state FROM rounds WHERE user_id = ?", (user_id,)).fetchone()
    return json.loads(row["state"]) if row else None


def drop_round(db, user_id):
    """Forget the round in progress."""
    db.execute("DELETE FROM rounds WHERE user_id = ?", (user_id,))
    db.commit()
