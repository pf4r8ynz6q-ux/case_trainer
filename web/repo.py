"""Everything the website reads and writes, behind named methods (the data-layer interface).

The views never contain SQL. They call ``repo.users``, ``repo.guard`` and ``repo.learning``.
This file is the SQLite implementation; another database (for example Cloudflare D1 through its
HTTP API) only has to provide the same three objects with the same methods. Every method
commits its own change, so a backend does not need multi-statement transactions.
"""
import json
from collections import namedtuple
from types import SimpleNamespace

Token = namedtuple("Token", "user_id kind token_hash data expires")
MAX_DEVICES = 20  # remembered browsers per user (for new-login alerts)
MAX_LOG = 1000  # admin actions kept


# Yes/no settings of a user: e-mails about new logins, vocabulary in the daily mix, answers read
# aloud
SWITCHES = ("login_alerts", "mix_vocab", "speak_auto", "welcomed")


class UserStore:
    """Accounts."""

    def __init__(self, conn):
        """Use an open SQLite connection."""
        self.conn = conn

    def _row(self, sql, value):
        """One row for a single-parameter query."""
        return self.conn.execute(sql, (value,)).fetchone()

    def _update(self, sql, params):
        """Run a change and save it."""
        self.conn.execute(sql, params)
        self.conn.commit()

    def by_id(self, user_id):
        """The user with this id, or None."""
        return self._row("SELECT * FROM users WHERE id = ?", user_id)

    def by_id_with_round(self, user_id):
        """The user plus the saved round (column ``round_state``, JSON or None) in one query.

        A quiz page needs both; with D1 every query is a trip over the internet.
        """
        return self._row("SELECT users.*, rounds.state AS round_state FROM users "
                         "LEFT JOIN rounds ON rounds.user_id = users.id WHERE users.id = ?",
                         user_id)

    def by_name(self, username):
        """The user with this name (case-insensitive), or None."""
        return self._row("SELECT * FROM users WHERE username = ?", username)

    def by_email(self, email):
        """The user with this e-mail address (case-insensitive), or None."""
        return self._row("SELECT * FROM users WHERE lower(email) = lower(?)", email)

    def create(self, username, pw_hash, created, email=None):
        """Insert a user, who still has to get the welcome message, and return the row."""
        self._update("INSERT INTO users (username, pw_hash, created, email, welcomed) "
                     "VALUES (?, ?, ?, ?, 0)",
                     (username, pw_hash, created, email or None))
        return self.by_name(username)

    def list_all(self):
        """All users, oldest first (for the admin tool)."""
        return self.conn.execute("SELECT * FROM users ORDER BY id").fetchall()

    def set_theme(self, user_id, theme):
        """Remember the light or dark look."""
        self._update("UPDATE users SET theme = ? WHERE id = ?", (theme, user_id))

    def set_access(self, user_id, text):
        """Remember the accessibility settings (web/access.py). They replace the colorblind
        switch of earlier versions, which is only read once, to carry the choice over."""
        self._update("UPDATE users SET access = ?, colorblind = 0 WHERE id = ?", (text, user_id))

    def set_password(self, user_id, pw_hash):
        """Store a new password hash."""
        self._update("UPDATE users SET pw_hash = ? WHERE id = ?", (pw_hash, user_id))

    def set_password_by_name(self, username, pw_hash):
        """Admin tool: store a new password hash for a name."""
        self._update("UPDATE users SET pw_hash = ? WHERE username = ?", (pw_hash, username))

    def set_email(self, user_id, email, verified=False):
        """Store an address (or None to remove it) and whether it is already verified."""
        self._update("UPDATE users SET email = ?, email_verified = ? WHERE id = ?",
                     (email or None, int(bool(verified and email)), user_id))

    def verify_email(self, user_id, email):
        """Mark the address verified, but only if it is still the one on file."""
        self._update("UPDATE users SET email_verified = 1 "
                     "WHERE id = ? AND lower(email) = lower(?)", (user_id, email))

    def set_switch(self, user_id, name, on):
        """Turn one of the yes/no settings (``SWITCHES``) on or off."""
        if name not in SWITCHES:
            raise ValueError(name)
        self._update(f"UPDATE users SET {name} = ? WHERE id = ?", (int(bool(on)), user_id))

    def set_menu_open(self, user_id, text):
        """Remember which sections of the quiz menu are open (web/quiz.py)."""
        self._update("UPDATE users SET menu_open = ? WHERE id = ?", (text, user_id))

    def set_notice_marks(self, user_id, text):
        """Remember which notifications were read or deleted (web/notices.py)."""
        self._update("UPDATE users SET notice_marks = ? WHERE id = ?", (text, user_id))

    def set_totp(self, user_id, secret, enabled):
        """Store an authenticator secret (None clears it) and whether it is switched on."""
        self._update("UPDATE users SET totp_secret = ?, totp_enabled = ?, totp_last = 0, "
                     "recovery = '[]' WHERE id = ?", (secret, int(bool(enabled)), user_id))

    def accept_totp(self, user_id, counter):
        """Remember the last used time step so a code cannot be used twice."""
        self._update("UPDATE users SET totp_last = ? WHERE id = ?", (counter, user_id))

    def set_recovery(self, user_id, hashes):
        """Store the hashes of the unused recovery codes."""
        self._update("UPDATE users SET recovery = ? WHERE id = ?", (json.dumps(hashes), user_id))

    def delete(self, user_id):
        """Delete the user and, through the foreign keys, everything stored with them."""
        self._update("DELETE FROM users WHERE id = ?", (user_id,))

    def delete_by_name(self, username):
        """Admin tool: delete a user by name."""
        self._update("DELETE FROM users WHERE username = ?", (username,))


class PasskeyStore:
    """Face ID / fingerprint sign-in keys: one row per device (public key only)."""

    def __init__(self, conn):
        """Use an open SQLite connection."""
        self.conn = conn

    def _update(self, sql, params):
        """Run a change and save it."""
        self.conn.execute(sql, params)
        self.conn.commit()

    def for_user(self, user_id):
        """The devices of one user, oldest first."""
        return self.conn.execute("SELECT * FROM passkeys WHERE user_id = ? ORDER BY id",
                                 (user_id,)).fetchall()

    def by_credential(self, cred_id):
        """The device with this credential id, or None."""
        return self.conn.execute("SELECT * FROM passkeys WHERE cred_id = ?",
                                 (cred_id,)).fetchone()

    def add(self, user_id, device):
        """Keep a new device: a dict with cred_id, public_key, sign_count, name and created."""
        self._update("INSERT INTO passkeys (user_id, cred_id, public_key, sign_count, name, "
                     "created) VALUES (?, ?, ?, ?, ?, ?)",
                     (user_id, device["cred_id"], device["public_key"], device["sign_count"],
                      device["name"], device["created"]))

    def set_sign_count(self, key_id, count):
        """Remember the counter the device reported last."""
        self._update("UPDATE passkeys SET sign_count = ? WHERE id = ?", (count, key_id))

    def delete(self, user_id, key_id):
        """Forget one device of this user (never somebody else's)."""
        self._update("DELETE FROM passkeys WHERE id = ? AND user_id = ?", (key_id, user_id))

    def delete_all(self, user_id):
        """Forget every device of this user."""
        self._update("DELETE FROM passkeys WHERE user_id = ?", (user_id,))


class Guard:
    """Throttling, single-use e-mail tokens and remembered browsers."""

    def __init__(self, conn):
        """Use an open SQLite connection."""
        self.conn = conn

    def count_attempts(self, key, ip_address, since):
        """How many attempts this key and this address made since a time: (by key, by ip)."""
        by_key = self.conn.execute("SELECT COUNT(*) FROM login_attempts WHERE username = ? "
                                   "AND ts > ?", (key, since)).fetchone()[0]
        by_ip = self.conn.execute("SELECT COUNT(*) FROM login_attempts WHERE ip = ? AND ts > ?",
                                  (ip_address, since)).fetchone()[0]
        return by_key, by_ip

    def add_attempt(self, key, ip_address, now, keep_after):
        """Record an attempt and forget records older than ``keep_after``."""
        self.conn.execute("DELETE FROM login_attempts WHERE ts < ?", (keep_after,))
        self.conn.execute("INSERT INTO login_attempts (username, ip, ts) VALUES (?, ?, ?)",
                          (key, ip_address, now))
        self.conn.commit()

    def add_token(self, token):
        """Store a token (only its hash is ever kept); older ones of the same kind go."""
        self.conn.execute("DELETE FROM tokens WHERE user_id = ? AND kind = ?",
                          (token.user_id, token.kind))
        self.conn.execute("INSERT INTO tokens (user_id, kind, token_hash, data, expires) "
                          "VALUES (?, ?, ?, ?, ?)", tuple(token))
        self.conn.commit()

    @staticmethod
    def _token(row):
        """A ``Token`` from a database row, or None."""
        if row is None:
            return None
        return Token(row["user_id"], row["kind"], row["token_hash"], row["data"], row["expires"])

    def peek_token(self, kind, token_hash, now):
        """Look at a token without using it up."""
        return self._token(self.conn.execute(
            "SELECT * FROM tokens WHERE kind = ? AND token_hash = ? AND expires > ?",
            (kind, token_hash, now)).fetchone())

    def take_token(self, kind, token_hash, now):
        """Use a token up: returns it once, then never again.

        One statement deletes and returns the row, so two requests cannot both get it.
        """
        row = self.conn.execute(
            "DELETE FROM tokens WHERE kind = ? AND token_hash = ? AND expires > ? "
            "RETURNING user_id, kind, token_hash, data, expires",
            (kind, token_hash, now)).fetchone()
        self.conn.commit()
        return self._token(row)

    def drop_tokens(self, user_id, kind):
        """Cancel every token of one kind for a user."""
        self.conn.execute("DELETE FROM tokens WHERE user_id = ? AND kind = ?", (user_id, kind))
        self.conn.commit()

    def note_device(self, user_id, fingerprint, now):
        """Remember a browser: 'first' (no browser known before), 'new' or 'known'."""
        known = self.conn.execute("SELECT COUNT(*) FROM devices WHERE user_id = ?",
                                  (user_id,)).fetchone()[0]
        added = self.conn.execute(
            "INSERT INTO devices (user_id, fp, seen) VALUES (?, ?, ?) "
            "ON CONFLICT (user_id, fp) DO NOTHING RETURNING fp",
            (user_id, fingerprint, now)).fetchone()
        if added is None:
            self.conn.execute("UPDATE devices SET seen = ? WHERE user_id = ? AND fp = ?",
                              (now, user_id, fingerprint))
        self.conn.execute(
            "DELETE FROM devices WHERE user_id = ? AND fp NOT IN "
            "(SELECT fp FROM devices WHERE user_id = ? ORDER BY seen DESC LIMIT ?)",
            (user_id, user_id, MAX_DEVICES))
        self.conn.commit()
        if added is None:
            return "known"
        return "first" if known == 0 else "new"


class Learning:
    """Quiz history and the round in progress."""

    def __init__(self, conn):
        """Use an open SQLite connection."""
        self.conn = conn
        self.known = None  # (user id, saved state text) fetched together with the user

    def prefetched(self, user_id, state_text):
        """Remember a round state that was read together with the user (see by_id_with_round)."""
        self.known = (user_id, state_text)

    def runs_of(self, user_id):
        """All finished rounds of a user as dicts, oldest first."""
        runs = []
        for row in self.conn.execute("SELECT * FROM runs WHERE user_id = ? ORDER BY id",
                                     (user_id,)):
            run = {"id": row["id"], "quiz": row["quiz"], "lang": row["lang"], "ts": row["ts"],
                   "score": row["score"], "total": row["total"],
                   "items": json.loads(row["items"])}
            if row["derived"]:
                run["derived"] = True
            runs.append(run)
        return runs

    def add_run(self, user_id, run, derived):
        """Store a finished round and return its id."""
        row = self.conn.execute(
            "INSERT INTO runs (user_id, quiz, lang, ts, score, total, derived, items) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?) RETURNING id",
            (user_id, run["quiz"], run["lang"], run["ts"], run["score"], run["total"],
             int(derived), json.dumps(run["items"], ensure_ascii=False))).fetchone()
        self.conn.commit()
        return row["id"]

    def clear_runs(self, user_id):
        """Delete a user's whole history."""
        self.conn.execute("DELETE FROM runs WHERE user_id = ?", (user_id,))
        self.conn.commit()

    def run_of(self, user_id, run_id):
        """One round of this user (never somebody else's), or None."""
        return self.conn.execute("SELECT * FROM runs WHERE id = ? AND user_id = ?",
                                 (run_id, user_id)).fetchone()

    def save_round(self, user_id, state, updated):
        """Keep the round in progress (one per user; a new one replaces it)."""
        self.conn.execute(
            "INSERT INTO rounds (user_id, state, updated) VALUES (?, ?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET state = excluded.state, "
            "updated = excluded.updated", (user_id, json.dumps(state, ensure_ascii=False), updated))
        self.conn.commit()
        self.known = None

    def load_round(self, user_id):
        """The saved round state, or None."""
        if self.known is not None and self.known[0] == user_id:
            text = self.known[1]
        else:
            row = self.conn.execute("SELECT state FROM rounds WHERE user_id = ?",
                                    (user_id,)).fetchone()
            text = row["state"] if row else None
        return json.loads(text) if text else None

    def drop_round(self, user_id):
        """Forget the round in progress."""
        self.conn.execute("DELETE FROM rounds WHERE user_id = ?", (user_id,))
        self.conn.commit()
        self.known = None


class AdminStore:
    """What the admin pages read and change: switches, roles, disabled accounts and the log.

    Every change names the role the account must still have, so a change that arrives late (the
    account was promoted in the meantime) does nothing. A super user is never touched from here.
    """

    CARD = ("SELECT id, username, email, email_verified, created, role, disabled, totp_enabled, "
            "(SELECT COUNT(*) FROM runs WHERE runs.user_id = users.id) AS runs, "
            "(SELECT COUNT(*) FROM passkeys WHERE passkeys.user_id = users.id) AS devices, "
            "(SELECT MAX(seen) FROM devices WHERE devices.user_id = users.id) AS seen FROM users ")

    def __init__(self, conn):
        """Use an open SQLite connection."""
        self.conn = conn

    def _change(self, sql, params=()):
        """Run a change that returns the rows it touched; True if there were any."""
        rows = self.conn.execute(sql, params).fetchall()
        self.conn.commit()
        return bool(rows)

    def site(self, now):
        """(switches as a dict of texts, notifications that have not ended), in one query:
        every page needs both, and with D1 each query is a trip over the internet."""
        rows = self.conn.execute(
            "SELECT 0 AS id, name AS title, value AS body, 'switch' AS kind, 0 AS created, "
            "0 AS ends FROM settings UNION ALL "
            "SELECT id, title, body, kind, created, ends FROM notices WHERE ends = 0 OR ends > ? "
            "ORDER BY id DESC", (now,)).fetchall()
        return ({row["title"]: row["body"] for row in rows if row["kind"] == "switch"},
                [dict(row) for row in rows if row["kind"] != "switch"])

    def set_setting(self, name, value):
        """Store one switch."""
        self.conn.execute("INSERT INTO settings (name, value) VALUES (?, ?) "
                          "ON CONFLICT(name) DO UPDATE SET value = excluded.value", (name, value))
        self.conn.commit()

    def add_log(self, when, actor, action, target=""):
        """Write down who did what (names, not ids: the account may be gone later)."""
        self.conn.execute("INSERT INTO admin_log (ts, actor, action, target) "
                          "VALUES (?, ?, ?, ?)", (when, actor, action, target))
        self.conn.execute("DELETE FROM admin_log WHERE id <= "
                          "(SELECT MAX(id) FROM admin_log) - ?", (MAX_LOG,))
        self.conn.commit()

    def recent_log(self, limit):
        """The latest actions, newest first."""
        return self.conn.execute("SELECT * FROM admin_log ORDER BY id DESC LIMIT ?",
                                 (limit,)).fetchall()

    def counts(self):
        """How many accounts there are: total, staff and disabled."""
        return self.conn.execute(
            "SELECT COUNT(*) AS total, COALESCE(SUM(role != 'user'), 0) AS staff, "
            "COALESCE(SUM(disabled), 0) AS disabled FROM users").fetchone()

    def find(self, text, limit):
        """Accounts whose name or address contains a text ('' = all): staff first, then by name."""
        return self.conn.execute(
            self.CARD + "WHERE instr(lower(username), lower(?)) > 0 "
            "OR instr(lower(COALESCE(email, '')), lower(?)) > 0 "
            "ORDER BY role = 'user', username COLLATE NOCASE LIMIT ?",
            (text, text, limit)).fetchall()

    def card(self, user_id):
        """One account as the admin pages show it (no password hash, no secrets), or None."""
        return self.conn.execute(self.CARD + "WHERE id = ?", (user_id,)).fetchone()

    def set_role(self, user_id, was, role):
        """Make a user an admin or the other way round; False if the role was not ``was``."""
        return self._change("UPDATE users SET role = ? WHERE id = ? AND role = ? "
                            "AND role != 'super' RETURNING id", (role, user_id, was))

    def set_disabled(self, user_id, was, on):
        """Disable or enable an account whose role is still ``was``."""
        return self._change("UPDATE users SET disabled = ? WHERE id = ? AND role = ? "
                            "AND role != 'super' RETURNING id", (int(bool(on)), user_id, was))

    def delete_disabled(self, user_id):
        """Delete an account and all its data, but only while it is disabled."""
        return self._change("DELETE FROM users WHERE id = ? AND disabled = 1 "
                            "AND role != 'super' RETURNING id", (user_id,))

    def clear_learning(self, user_id=None):
        """Delete finished rounds and the round in progress of one user, or of everyone."""
        for table in ("runs", "rounds"):
            if user_id is None:
                self.conn.execute(f"DELETE FROM {table}")
            else:
                self.conn.execute(f"DELETE FROM {table} WHERE user_id = ?", (user_id,))
        self.conn.commit()


class NoticeStore:
    """The notifications admins write for all users."""

    def __init__(self, conn):
        """Use an open SQLite connection."""
        self.conn = conn

    def _change(self, sql, params):
        """Run a change that returns the rows it touched; True if there were any."""
        rows = self.conn.execute(sql, params).fetchall()
        self.conn.commit()
        return bool(rows)

    def latest(self, limit):
        """All of them, also the ones that have ended, newest first."""
        return self.conn.execute("SELECT * FROM notices ORDER BY id DESC LIMIT ?",
                                 (limit,)).fetchall()

    def get(self, notice_id):
        """One notification, or None."""
        return self.conn.execute("SELECT * FROM notices WHERE id = ?", (notice_id,)).fetchone()

    def add(self, notice):
        """Store a new one (dict with title, body, kind, created and ends)."""
        self._change("INSERT INTO notices (title, body, kind, created, ends) "
                     "VALUES (?, ?, ?, ?, ?) RETURNING id",
                     tuple(notice[name] for name in ("title", "body", "kind", "created", "ends")))

    def change(self, notice_id, notice):
        """New text, kind and end; False if it is gone."""
        return self._change("UPDATE notices SET title = ?, body = ?, kind = ?, ends = ? "
                            "WHERE id = ? RETURNING id",
                            (notice["title"], notice["body"], notice["kind"], notice["ends"],
                             notice_id))

    def delete(self, notice_id):
        """Remove it for everyone; False if it is gone already."""
        return self._change("DELETE FROM notices WHERE id = ? RETURNING id", (notice_id,))

    def marks(self):
        """(what each user has read or deleted, as stored; number of accounts)."""
        rows = self.conn.execute("SELECT notice_marks FROM users").fetchall()
        return [row["notice_marks"] for row in rows if row["notice_marks"]], len(rows)


class InviteStore:
    """Links that let somebody create an admin account (only the hash of a link is kept)."""

    def __init__(self, conn):
        """Use an open SQLite connection."""
        self.conn = conn

    def _change(self, sql, params):
        """Run a change that returns the rows it touched; True if there were any."""
        rows = self.conn.execute(sql, params).fetchall()
        self.conn.commit()
        return bool(rows)

    def add(self, invite, now):
        """Store an invitation (dict with email, token_hash, sender_id and expires). An older one
        for the same address stops working; the ones that have run out go as well."""
        self.conn.execute("DELETE FROM invites WHERE expires <= ? OR lower(email) = lower(?)",
                          (now, invite["email"]))
        self._change("INSERT INTO invites (email, token_hash, sender_id, expires) "
                     "VALUES (?, ?, ?, ?) RETURNING id",
                     tuple(invite[name] for name in ("email", "token_hash", "sender_id",
                                                     "expires")))

    def waiting(self, now):
        """The invitations that can still be used, newest first."""
        return self.conn.execute("SELECT id, email, expires FROM invites WHERE expires > ? "
                                 "ORDER BY id DESC", (now,)).fetchall()

    def find(self, token_hash, now):
        """The invitation behind a link, with the name of its ``sender``, or None. It counts only
        as long as the sender is a super user whose account is not disabled."""
        return self.conn.execute(
            "SELECT invites.id, invites.email, invites.expires, invites.sender_id, "
            "users.username AS sender FROM invites JOIN users ON users.id = invites.sender_id "
            "WHERE invites.token_hash = ? AND invites.expires > ? AND users.role = 'super' "
            "AND users.disabled = 0", (token_hash, now)).fetchone()

    def take(self, invite_id):
        """Use an invitation up, or cancel it: True once, then never again."""
        return self._change("DELETE FROM invites WHERE id = ? RETURNING id", (invite_id,))


def open_repo(conn):
    """The data objects for one open SQLite connection."""
    return SimpleNamespace(users=UserStore(conn), guard=Guard(conn), learning=Learning(conn),
                           passkeys=PasskeyStore(conn), admin=AdminStore(conn),
                           notices=NoticeStore(conn), invites=InviteStore(conn))
