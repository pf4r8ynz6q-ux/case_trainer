"""SQLite access: one connection per request, schema created and upgraded on start-up."""
import sqlite3

from flask import current_app, g

from web.d1 import D1Client, D1Connection
from web.repo import open_repo  # noqa: F401  (re-exported for the admin tool)

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    pw_hash TEXT NOT NULL,
    created TEXT NOT NULL,
    theme TEXT NOT NULL DEFAULT 'light',
    totp_secret TEXT,
    email TEXT,
    email_verified INTEGER NOT NULL DEFAULT 0,
    login_alerts INTEGER NOT NULL DEFAULT 1,
    totp_enabled INTEGER NOT NULL DEFAULT 0,
    totp_last INTEGER NOT NULL DEFAULT 0,
    recovery TEXT NOT NULL DEFAULT '[]',
    colorblind INTEGER NOT NULL DEFAULT 0,
    role TEXT NOT NULL DEFAULT 'user',
    disabled INTEGER NOT NULL DEFAULT 0,
    access TEXT NOT NULL DEFAULT '',
    mix_vocab INTEGER NOT NULL DEFAULT 0,
    menu_open TEXT NOT NULL DEFAULT '',
    speak_auto INTEGER NOT NULL DEFAULT 0,
    notice_marks TEXT NOT NULL DEFAULT '',
    welcomed INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    quiz TEXT NOT NULL,
    lang TEXT NOT NULL,
    ts TEXT NOT NULL,
    score INTEGER NOT NULL,
    total INTEGER NOT NULL,
    derived INTEGER NOT NULL DEFAULT 0,
    items TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS runs_by_user ON runs (user_id, id);
CREATE TABLE IF NOT EXISTS rounds (
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    state TEXT NOT NULL,
    updated TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS login_attempts (
    id INTEGER PRIMARY KEY,
    username TEXT NOT NULL,
    ip TEXT NOT NULL,
    ts REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS attempts_by_time ON login_attempts (ts);
CREATE TABLE IF NOT EXISTS tokens (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    token_hash TEXT NOT NULL UNIQUE,
    data TEXT NOT NULL DEFAULT '',
    expires REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS passkeys (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    cred_id TEXT NOT NULL UNIQUE,
    public_key TEXT NOT NULL,
    sign_count INTEGER NOT NULL DEFAULT 0,
    name TEXT NOT NULL,
    created TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS passkeys_by_user ON passkeys (user_id);
CREATE TABLE IF NOT EXISTS devices (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    fp TEXT NOT NULL,
    seen REAL NOT NULL,
    PRIMARY KEY (user_id, fp)
);
CREATE TABLE IF NOT EXISTS settings (
    name TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS admin_log (
    id INTEGER PRIMARY KEY,
    ts TEXT NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    target TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS notices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    body TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL DEFAULT 'news',
    created REAL NOT NULL,
    ends REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS invites (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL,
    token_hash TEXT NOT NULL UNIQUE,
    sender_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires REAL NOT NULL
);
"""

# Columns added after the first release: (name, definition) for databases made by older versions
NEW_USER_COLUMNS = (
    ("email", "TEXT"),
    ("email_verified", "INTEGER NOT NULL DEFAULT 0"),
    ("login_alerts", "INTEGER NOT NULL DEFAULT 1"),
    ("totp_enabled", "INTEGER NOT NULL DEFAULT 0"),
    ("totp_last", "INTEGER NOT NULL DEFAULT 0"),
    ("recovery", "TEXT NOT NULL DEFAULT '[]'"),
    ("colorblind", "INTEGER NOT NULL DEFAULT 0"),
    ("role", "TEXT NOT NULL DEFAULT 'user'"),  # user, admin or super (web/panel.py)
    ("disabled", "INTEGER NOT NULL DEFAULT 0"),
    ("access", "TEXT NOT NULL DEFAULT ''"),  # accessibility settings (web/access.py)
    ("mix_vocab", "INTEGER NOT NULL DEFAULT 0"),  # vocabulary in the daily mix (web/account.py)
    ("menu_open", "TEXT NOT NULL DEFAULT ''"),  # open and closed menu sections (web/quiz.py)
    ("speak_auto", "INTEGER NOT NULL DEFAULT 0"),  # read every answer aloud (web/account.py)
    ("notice_marks", "TEXT NOT NULL DEFAULT ''"),  # notifications read or deleted (web/notices.py)
    ("welcomed", "INTEGER NOT NULL DEFAULT 1"),  # 0 = a new user, see web/welcome.py
)
INDEXES = "CREATE UNIQUE INDEX IF NOT EXISTS users_email ON users (lower(email));"


def connect(path):
    """Open a connection with foreign keys on and rows addressable by column name."""
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def open_backend(config):
    """A connection to Cloudflare D1 when ``config["D1"]`` is set, else to the SQLite file."""
    settings = config.get("D1")
    if settings:
        return D1Connection(D1Client(settings["account"], settings["database"],
                                     settings["token"], settings["api"]))
    return connect(config["DATABASE"])


def get_db():
    """The connection of the current request (opened on first use)."""
    if "db" not in g:
        g.db = open_backend(current_app.config)
    return g.db


def get_repo():
    """The data objects (``users``, ``guard``, ``learning``) of the current request."""
    if "repo" not in g:
        g.repo = open_repo(get_db())
    return g.repo


def close_db(_exc=None):
    """Close the request's connection."""
    g.pop("repo", None)
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def init_db(path):
    """Create the tables if they do not exist yet (safe to run on every start)."""
    conn = connect(path)
    conn.execute("PRAGMA journal_mode = WAL")
    conn.executescript(SCHEMA)
    have = {row["name"] for row in conn.execute("PRAGMA table_info(users)")}
    for name, definition in NEW_USER_COLUMNS:
        if name not in have:
            conn.execute(f"ALTER TABLE users ADD COLUMN {name} {definition}")
    conn.executescript(INDEXES)
    conn.commit()
    conn.close()


def init_backend(config):
    """``init_db`` for either backend (D1 gets its statements one request at a time)."""
    if not config.get("D1"):
        init_db(config["DATABASE"])
        return
    conn = open_backend(config)
    for statement in (SCHEMA + INDEXES).split(";"):
        if statement.strip():
            conn.execute(statement.strip())
    have = {row["name"] for row in conn.execute("PRAGMA table_info(users)").fetchall()}
    for name, definition in NEW_USER_COLUMNS:  # a database made by an older version
        if name not in have:
            conn.execute(f"ALTER TABLE users ADD COLUMN {name} {definition}")
