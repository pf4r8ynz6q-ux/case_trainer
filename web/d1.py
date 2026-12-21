"""Cloudflare D1 through its HTTP API, shaped like the part of ``sqlite3`` the data layer uses.

D1 is SQLite, so ``web/repo.py`` runs its SQL unchanged: ``D1Connection.execute`` sends the
statement to the ``/query`` endpoint and hands back a cursor with ``fetchone`` / ``fetchall``.
Each statement is one HTTP request and is saved on its own (``commit`` does nothing), which is
what ``repo.py`` is written for.

Settings come from the environment (see ``settings_from_environment``). The API token is only
ever sent in the Authorization header; it is not put in errors or logs.
"""
import http.client
import json
import os
import threading
import time
import urllib.parse
import uuid
from typing import NamedTuple

API = "https://api.cloudflare.com/client/v4"
INSIDE = "http://d1.worker"  # the Worker's D1 binding, as seen from the container (worker/)
TIMEOUT = 20  # seconds per request
TRIES = 3  # reads are tried this often when D1 or the network hiccups
READ_WORDS = ("select", "pragma", "with")
IDLE_LIMIT = 4  # seconds; a connection idle for longer is dropped (the server may have closed it)


class Held(NamedTuple):
    """An open connection kept for the next query, and when it was last used."""

    conn: http.client.HTTPConnection
    stamp: float


_WATCH = threading.local()  # time spent in D1 by this thread's current request (timing.py)


def reset_stopwatch():
    """Start counting D1 statements and their time for a new request."""
    _WATCH.count, _WATCH.spent = 0, 0.0


def stopwatch():
    """(statements, seconds) since the last reset on this thread."""
    return getattr(_WATCH, "count", 0), getattr(_WATCH, "spent", 0.0)


class D1Error(RuntimeError):
    """A request to D1 failed (the message never contains the API token)."""


class Row(dict):
    """A result row: ``row["name"]`` like ``sqlite3.Row``, and ``row[0]`` for the first column."""

    def __getitem__(self, key):
        """Look a column up by name or by position."""
        if isinstance(key, int):
            return list(self.values())[key]
        return super().__getitem__(key)


class Cursor:
    """The rows one statement returned."""

    def __init__(self, rows):
        """Wrap a list of ``Row`` objects."""
        self.rows = rows

    def fetchone(self):
        """The first row, or None."""
        return self.rows[0] if self.rows else None

    def fetchall(self):
        """All rows."""
        return list(self.rows)

    def __iter__(self):
        """Iterate over the rows."""
        return iter(self.rows)


def settings_from_environment(env=None):
    """The D1 settings from CT_D1_ACCOUNT_ID / _DATABASE_ID / _API_TOKEN, or None if unused."""
    env = os.environ if env is None else env
    names = {"account": "CT_D1_ACCOUNT_ID", "database": "CT_D1_DATABASE_ID",
             "token": "CT_D1_API_TOKEN"}
    values = {key: env.get(name, "").strip() for key, name in names.items()}
    if not any(values.values()):
        return None
    missing = [names[key] for key, value in values.items() if not value]
    if missing:
        raise RuntimeError("D1 needs all of CT_D1_ACCOUNT_ID, CT_D1_DATABASE_ID and "
                           "CT_D1_API_TOKEN; missing: " + ", ".join(missing))
    values["api"] = env.get("CT_D1_API", API).rstrip("/")
    return values


def _message(payload, status):
    """What went wrong, from Cloudflare's error list when there is one."""
    errors = payload.get("errors") if isinstance(payload, dict) else None
    text = "; ".join(str(item.get("message", item)) for item in errors or [])
    return f"D1 request failed (HTTP {status}): {text or 'no details'}"


class D1Client:
    """Sends SQL to one D1 database."""

    def __init__(self, account, database, token, api=API):
        """``token`` is a Cloudflare API token that may edit this D1 database."""
        url = f"{api}/accounts/{account}/d1/database/{database}/query"
        if not url.startswith(("https://", "http://127.0.0.1", "http://localhost", INSIDE)):
            raise ValueError("The D1 API address must be https")
        self.url = url
        self.parts = urllib.parse.urlsplit(url)
        self.token = token
        self.inside = api == INSIDE  # the Worker binding: every reply is matched to its request
        self._local = threading.local()  # one open connection per thread

    def query(self, sql, params=()):
        """Run one statement and return its rows as a list of ``Row``."""
        message = {"sql": sql, "params": list(params)}
        if self.inside:
            message["id"] = uuid.uuid4().hex
        body = json.dumps(message).encode()
        read_only = sql.lstrip().lower().startswith(READ_WORDS)
        started = time.perf_counter()
        try:
            payload = self._send(body, read_only)
        finally:
            _WATCH.count = getattr(_WATCH, "count", 0) + 1
            _WATCH.spent = getattr(_WATCH, "spent", 0.0) + time.perf_counter() - started
        if self.inside and payload.get("id") != message["id"]:
            raise D1Error("The Worker's D1 bridge answered a different request")
        results = payload.get("result") or [{}]
        return [Row(row) for row in results[0].get("results") or []]

    def query_one(self, sql, params=()):
        """Run one statement and return its first row, or None."""
        rows = self.query(sql, params)
        return rows[0] if rows else None

    def _connection(self):
        """This thread's open connection to the API, or a new one (kept for the next query)."""
        held = getattr(self._local, "held", None)
        if held is not None and time.monotonic() - held.stamp <= IDLE_LIMIT:
            return held.conn, True
        self._drop()
        connect = (http.client.HTTPSConnection if self.parts.scheme == "https"
                   else http.client.HTTPConnection)
        return connect(self.parts.netloc, timeout=TIMEOUT), False

    def _drop(self):
        """Close this thread's connection."""
        held = getattr(self._local, "held", None)
        self._local.held = None
        if held is not None:
            held.conn.close()

    def _post(self, body, read_only):
        """One POST; (status, bytes). A stale reused connection is retried once, reads only."""
        headers = {"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"}
        if self.inside:
            headers["Connection"] = "close"  # new connection each time
        for fresh_try in (False, True):
            conn, reused = self._connection()
            try:
                conn.request("POST", self.parts.path, body, headers)
                reply = conn.getresponse()
                data = reply.read()
            except (OSError, http.client.HTTPException):
                self._drop()
                if not (reused and read_only) or fresh_try:
                    raise
                continue
            if reply.will_close:
                conn.close()
                self._local.held = None
            else:
                self._local.held = Held(conn, time.monotonic())
            return reply.status, data
        raise OSError("not reached")  # keeps the function total

    def _send(self, body, read_only):
        """POST a request; try again on rate limits, and on server or network trouble if safe."""
        for attempt in range(1, TRIES + 1):
            try:
                status, data = self._post(body, read_only)
            except (OSError, http.client.HTTPException):  # includes timeouts
                if not read_only or attempt == TRIES:  # a write may or may not have happened
                    raise D1Error("D1 could not be reached") from None
            else:
                payload = self._json(data)
                if status < 400:
                    return self._checked(payload, status)
                retry = status == 429 or (read_only and status >= 500)
                if not retry or attempt == TRIES:
                    raise D1Error(_message(payload, status))
            time.sleep(0.4 * attempt)
        raise D1Error("D1 request failed")  # not reached; keeps the function total

    @staticmethod
    def _json(data):
        """The JSON body of a reply, or {}."""
        try:
            return json.loads(data)
        except ValueError:
            return {}

    @staticmethod
    def _checked(payload, status):
        """The payload, after making sure D1 says the request worked."""
        if not isinstance(payload, dict) or not payload.get("success"):
            raise D1Error(_message(payload, status))
        return payload


class D1Connection:
    """The few ``sqlite3.Connection`` methods ``repo.py`` calls, on top of ``D1Client``."""

    def __init__(self, client):
        """Use one client (it keeps one connection per thread, so sharing it is fine)."""
        self.client = client

    def execute(self, sql, params=()):
        """Run a statement; the cursor holds the rows it returned (also for RETURNING)."""
        return Cursor(self.client.query(sql, params))

    def commit(self):
        """Nothing to do: D1 saves every statement as it runs."""

    def close(self):
        """Nothing to close."""
