"""The Cloudflare D1 backend, against a local stand-in for D1's HTTP API (tests/fake_d1.py)."""
import re
import sqlite3
import time

import pytest  # pylint: disable=import-error

from fake_d1 import ACCOUNT, DATABASE, TOKEN, FakeD1
from web import create_app, d1, db
from web.repo import Token, open_repo

PASSWORD = "correct horse battery"


@pytest.fixture(name="fake")
def fake_fixture(tmp_path):
    """A stand-in D1 server on an empty database file, and its client."""
    path = tmp_path / "d1.db"
    server = FakeD1(str(path))
    server.client = d1.D1Client(**server.settings)
    server.path = str(path)
    yield server
    server.stop()


@pytest.fixture(name="no_sleep")
def no_sleep_fixture(monkeypatch):
    """Retries wait no real time."""
    monkeypatch.setattr(time, "sleep", lambda _seconds: None)


def test_query_sends_token_and_parameters_and_returns_rows(fake):
    """The request carries the bearer token, the SQL and the bound values; rows come back."""
    fake.client.query("CREATE TABLE t (a INTEGER, b TEXT)")
    fake.client.query("INSERT INTO t VALUES (?, ?)", (1, "x"))
    rows = fake.client.query("SELECT a, b FROM t WHERE a = ?", (1,))
    path, auth, body = fake.requests[-1]
    assert path.endswith(f"/accounts/{ACCOUNT}/d1/database/{DATABASE}/query")
    assert auth == f"Bearer {TOKEN}" and body == {"sql": "SELECT a, b FROM t WHERE a = ?",
                                                 "params": [1]}
    assert rows[0]["b"] == "x" and rows[0][0] == 1 and rows[0][1] == "x"
    assert fake.client.query_one("SELECT b FROM t WHERE a = ?", (1,))["b"] == "x"
    assert fake.client.query_one("SELECT b FROM t WHERE a = ?", (2,)) is None


def test_errors_are_reported_without_the_token(fake):
    """SQL errors and bad credentials raise D1Error; the message never holds the token."""
    with pytest.raises(d1.D1Error, match="no such table"):
        fake.client.query("SELECT * FROM missing")
    bad = d1.D1Client(ACCOUNT, DATABASE, "wrong-token", fake.settings["api"])
    with pytest.raises(d1.D1Error) as caught:
        bad.query("SELECT 1")
    assert "Authentication error" in str(caught.value) and "wrong-token" not in str(caught.value)


@pytest.mark.usefixtures("no_sleep")
def test_rate_limits_are_retried_and_writes_are_not_repeated_on_server_errors(fake):
    """429 is retried for any statement; a 5xx only for reads (a write may have happened)."""
    fake.client.query("CREATE TABLE t (a INTEGER)")
    fake.failures = [429, 429]
    fake.client.query("INSERT INTO t VALUES (1)")
    assert fake.client.query("SELECT COUNT(*) AS n FROM t")[0]["n"] == 1
    fake.failures = [503, 503]
    assert fake.client.query("SELECT COUNT(*) AS n FROM t")[0]["n"] == 1  # read: retried
    before = len(fake.requests)
    fake.failures = [503]
    with pytest.raises(d1.D1Error):
        fake.client.query("INSERT INTO t VALUES (2)")
    assert len(fake.requests) == before + 1  # write: one try only
    assert fake.client.query("SELECT COUNT(*) AS n FROM t")[0]["n"] == 1


@pytest.mark.usefixtures("no_sleep")
def test_unreachable_d1_raises():
    """A dead address gives D1Error, not a crash of another kind."""
    client = d1.D1Client("a", "b", "t", "http://127.0.0.1:9")
    with pytest.raises(d1.D1Error, match="could not be reached"):
        client.query("SELECT 1")


def test_api_address_must_be_https():
    """The token is never sent over plain http to a remote host."""
    with pytest.raises(ValueError):
        d1.D1Client("a", "b", "t", "http://api.example.org")


def test_settings_from_environment():
    """Nothing set: not used. Partly set: an error naming what is missing."""
    assert d1.settings_from_environment({}) is None
    with pytest.raises(RuntimeError, match="CT_D1_API_TOKEN"):
        d1.settings_from_environment({"CT_D1_ACCOUNT_ID": "a", "CT_D1_DATABASE_ID": "b"})
    got = d1.settings_from_environment({"CT_D1_ACCOUNT_ID": "a", "CT_D1_DATABASE_ID": "b",
                                        "CT_D1_API_TOKEN": "t"})
    assert got["api"] == d1.API and got["token"] == "t"


def test_schema_is_created_once_and_repo_works_on_d1(fake):
    """init_backend is repeatable, and tokens can be used up only once (RETURNING)."""
    config = {"D1": fake.settings}
    db.init_backend(config)
    db.init_backend(config)
    repo = open_repo(db.open_backend(config))
    user = repo.users.create("alice", "hash", "2026-01-01", "a@example.org")
    assert user["id"] == 1 and repo.users.by_email("A@EXAMPLE.ORG")["username"] == "alice"
    repo.guard.add_token(Token(user["id"], "reset", "h1", "a@example.org", time.time() + 60))
    assert repo.guard.take_token("reset", "h1", time.time()).data == "a@example.org"
    assert repo.guard.take_token("reset", "h1", time.time()) is None
    assert repo.guard.note_device(1, "fp", 1.0) == "first"
    assert repo.guard.note_device(1, "fp", 2.0) == "known"
    assert repo.guard.note_device(1, "other", 3.0) == "new"
    run = {"quiz": "q", "lang": "de", "ts": "t", "score": 1, "total": 2, "items": [{"ok": True}]}
    assert repo.learning.add_run(1, run, False) == 1
    assert repo.learning.runs_of(1)[0]["items"] == [{"ok": True}]


def test_a_site_on_d1_needs_a_fixed_secret_key(fake, monkeypatch):
    """Without CT_SECRET_KEY the key would change with every container start."""
    monkeypatch.delenv("CT_SECRET_KEY", raising=False)
    with pytest.raises(RuntimeError, match="CT_SECRET_KEY"):
        create_app({"D1": fake.settings, "MAILER": None})


def test_site_runs_on_d1_without_touching_the_disk(d1_app):
    """Register, log in and open pages: every query goes to D1 with the token."""
    client = d1_app.test_client()
    html = client.get("/register").get_data(as_text=True)
    csrf = re.search(r'name="_csrf" value="([^"]+)"', html).group(1)
    reply = client.post("/register", data={"username": "dora", "password": PASSWORD,
                                           "confirm": PASSWORD, "email": "d@example.org",
                                           "_csrf": csrf})
    assert reply.status_code == 302
    assert client.get("/quizzes").status_code == 200 and client.get("/stats").status_code == 200
    requests = d1_app.fake_d1.requests
    assert len(requests) > 5 and all(auth == f"Bearer {TOKEN}" for _p, auth, _b in requests)
    assert sqlite3.connect(d1_app.config["DATABASE"]).execute(
        "SELECT username FROM users").fetchone()[0] == "dora"
    assert len(d1_app.extensions["mailer"].outbox) == 1


def test_admin_tool_works_on_d1(fake, monkeypatch, capsys):
    """python -m web.admin uses D1 when the CT_D1_* variables are set."""
    from web import admin  # pylint: disable=import-outside-toplevel
    for name, value in (("CT_D1_ACCOUNT_ID", ACCOUNT), ("CT_D1_DATABASE_ID", DATABASE),
                        ("CT_D1_API_TOKEN", TOKEN), ("CT_D1_API", fake.settings["api"])):
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(admin, "_password", lambda: PASSWORD)
    admin.main(["create-user", "bob", "bob@example.org"])
    admin.main(["list-users"])
    assert "bob" in capsys.readouterr().out
    assert sqlite3.connect(fake.path).execute(
        "SELECT email_verified FROM users").fetchone()[0] == 1


def test_one_connection_serves_many_queries(fake):
    """Queries from one thread share a connection (no new TLS handshake for each)."""
    fake.client.query("CREATE TABLE t (a INTEGER)")
    for number in range(5):
        fake.client.query("INSERT INTO t VALUES (?)", (number,))
    assert len(fake.requests) == 6 and fake.connections == 1


def test_a_dead_connection_is_replaced_for_reads_but_a_write_is_not_repeated(fake):
    """A stale kept connection costs a read one retry; a write reports the failure."""
    fake.client.query("CREATE TABLE t (a INTEGER)")
    fake.client._local.held.conn.sock.close()  # pylint: disable=protected-access
    assert fake.client.query("SELECT count(*) AS n FROM t")[0]["n"] == 0
    fake.client._local.held.conn.sock.close()  # pylint: disable=protected-access
    with pytest.raises(d1.D1Error):
        fake.client.query("INSERT INTO t VALUES (1)")
    assert fake.client.query("SELECT count(*) AS n FROM t")[0]["n"] == 0


def test_an_idle_connection_is_not_reused(fake, monkeypatch):
    """After a pause the client starts a new connection instead of trusting the old one."""
    fake.client.query("CREATE TABLE t (a INTEGER)")
    real = time.monotonic
    monkeypatch.setattr(time, "monotonic", lambda: real() + d1.IDLE_LIMIT + 1)
    fake.client.query("SELECT 1")
    assert fake.connections == 2


def test_init_adds_new_user_columns_to_an_older_d1_database(fake):
    """A D1 database made before a column existed gets it on the next start."""
    old = db.SCHEMA.replace(",\n    colorblind INTEGER NOT NULL DEFAULT 0", "")
    assert "colorblind" not in old
    conn = sqlite3.connect(fake.path)
    conn.executescript(old)
    conn.close()
    config = {"D1": fake.settings}
    db.init_backend(config)
    db.init_backend(config)  # a second start changes nothing
    columns = [row["name"] for row in db.open_backend(config).execute(
        "PRAGMA table_info(users)").fetchall()]
    assert columns.count("colorblind") == 1


def test_the_workers_d1_binding_address_is_accepted():
    """http://d1.worker (the Worker's binding) is allowed; other plain http is not."""
    client = d1.D1Client("a", "b", "t", d1.INSIDE)
    assert client.parts.netloc == "d1.worker" and client.parts.scheme == "http"
    with pytest.raises(ValueError):
        d1.D1Client("a", "b", "t", "http://example.org")


def test_bridge_replies_must_match_their_request(fake):
    """Through the Worker bridge every reply carries the request's id; a mismatch is an error."""
    client = d1.D1Client(**fake.settings)
    client.inside = True  # as if CT_D1_API were http://d1.worker (the fake stands in for it)
    assert client.query("SELECT 1 AS one") == [{"one": 1}]
    assert "id" in fake.requests[-1][2]
    fake.echo_id = False
    with pytest.raises(d1.D1Error, match="different request"):
        client.query("SELECT 1 AS one")


def test_the_stopwatch_counts_statements_and_time(fake):
    """timing.py reports how many D1 statements a request ran and how long they took."""
    d1.reset_stopwatch()
    fake.client.query("CREATE TABLE t (x INTEGER)")
    fake.client.query("SELECT * FROM t")
    count, spent = d1.stopwatch()
    assert count == 2 and spent > 0
    d1.reset_stopwatch()
    assert d1.stopwatch() == (0, 0.0)
