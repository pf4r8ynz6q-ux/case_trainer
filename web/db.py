"""SQLite access: one connection per request, schema created on start-up."""
import sqlite3

from flask import current_app, g

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    pw_hash TEXT NOT NULL,
    created TEXT NOT NULL,
    theme TEXT NOT NULL DEFAULT 'light',
    totp_secret TEXT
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
"""


def connect(path):
    """Open a connection with foreign keys on and rows addressable by column name."""
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def get_db():
    """The connection of the current request (opened on first use)."""
    if "db" not in g:
        g.db = connect(current_app.config["DATABASE"])
    return g.db


def close_db(_exc=None):
    """Close the request's connection."""
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def init_db(path):
    """Create the tables if they do not exist yet (safe to run on every start)."""
    conn = connect(path)
    conn.execute("PRAGMA journal_mode = WAL")
    conn.executescript(SCHEMA)
    conn.commit()
    conn.close()
