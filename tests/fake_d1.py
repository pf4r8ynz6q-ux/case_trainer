"""A stand-in for Cloudflare's D1 HTTP API (POST .../d1/database/<id>/query) on a SQLite file.

It follows the documented request and response shapes, so the tests exercise the real HTTP
client code. It cannot show how Cloudflare's own service behaves.
"""
import json
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ACCOUNT, DATABASE, TOKEN = "acc123", "db456", "secret-token"
PATH = f"/accounts/{ACCOUNT}/d1/database/{DATABASE}/query"


class _CountingServer(ThreadingHTTPServer):
    """Counts the connections it accepts."""
    owner = None
    daemon_threads = True

    def get_request(self):
        """Accept a connection and count it."""
        self.owner.connections += 1
        return super().get_request()


class FakeD1:
    """A local server; ``script`` can queue failures to return before real answers."""

    def __init__(self, db_path):
        """Serve the SQLite file at ``db_path`` on a free local port."""
        self.db_path = db_path
        self.failures = []  # HTTP statuses to answer with first, one per request
        self.echo_id = True  # answer "id" like the Worker bridge does (tests switch it off)
        self.requests = []  # (path, authorization header, body) of every request
        self.connections = 0  # TCP connections accepted
        handler = self._handler()
        self.server = _CountingServer(("127.0.0.1", 0), handler)
        self.server.owner = self
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    @property
    def settings(self):
        """The ``D1`` settings that point the site at this server."""
        return {"account": ACCOUNT, "database": DATABASE, "token": TOKEN,
                "api": f"http://127.0.0.1:{self.server.server_port}"}

    def stop(self):
        """Shut the server down."""
        self.server.shutdown()
        self.server.server_close()

    def _handler(self):
        """The request handler class bound to this fake."""
        fake = self

        class Handler(BaseHTTPRequestHandler):
            """Answers POSTs like D1's /query endpoint."""
            protocol_version = "HTTP/1.1"  # keep-alive, as Cloudflare does
            wbufsize = 65536  # headers and body leave in one packet (no delayed-ACK stall)

            def log_message(self, *_args):
                """Keep the test output quiet."""

            def _reply(self, status, payload):
                """Send a JSON answer."""
                data = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_POST(self):  # pylint: disable=invalid-name
                """One SQL statement per request."""
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fake.requests.append((self.path, self.headers.get("Authorization"), body))
                if fake.failures:
                    self._reply(fake.failures.pop(0), {"success": False, "errors": [
                        {"code": 1000, "message": "scripted failure"}], "result": []})
                elif self.path != PATH or self.headers.get("Authorization") != f"Bearer {TOKEN}":
                    self._reply(403, {"success": False, "result": [], "errors": [
                        {"code": 10000, "message": "Authentication error"}]})
                else:
                    self._run(body)

            def _run(self, body):
                """Execute the statement and answer in D1's shape."""
                conn = sqlite3.connect(fake.db_path)
                conn.row_factory = sqlite3.Row
                conn.execute("PRAGMA foreign_keys = ON")
                try:
                    cursor = conn.execute(body["sql"], body.get("params", []))
                    rows = [dict(row) for row in cursor.fetchall()]
                    conn.commit()
                    meta = {"changes": max(cursor.rowcount, 0), "last_row_id": cursor.lastrowid}
                    answer = {"success": True, "errors": [], "messages": [],
                              "result": [{"success": True, "results": rows, "meta": meta}]}
                    if "id" in body and fake.echo_id:  # like the Worker's D1 bridge
                        answer["id"] = body["id"]
                    self._reply(200, answer)
                except sqlite3.Error as error:
                    self._reply(400, {"success": False, "result": [], "errors": [
                        {"code": 7500, "message": f"{type(error).__name__}: {error}"}]})
                finally:
                    conn.close()

        return Handler
