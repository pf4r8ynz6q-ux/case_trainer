"""Server-Timing header: how long the site and its database took for each request.

Browsers show it in the developer tools (Network, a request, Timing), so a slow Check can be
split into "the site" and "the database" without logging anything. No personal data is in it.
"""
import time

from flask import g

from web import d1


def start():
    """before_request: note the start time and zero the database stopwatch."""
    g.timing_start = time.perf_counter()
    d1.reset_stopwatch()


def add_header(response):
    """after_request: Server-Timing: app;dur=…, db;dur=…;desc="N statements"."""
    started = g.get("timing_start")
    if started is None:
        return response
    total = (time.perf_counter() - started) * 1000
    count, spent = d1.stopwatch()
    parts = [f"app;dur={total:.1f}"]
    if count:
        parts.append(f'db;dur={spent * 1000:.1f};desc="{count} D1 statements"')
    response.headers.add("Server-Timing", ", ".join(parts))
    return response


def init_timing(app):
    """Register the two hooks (first, so the time includes everything after them)."""
    app.before_request_funcs.setdefault(None, []).insert(0, start)
    app.after_request(add_header)
