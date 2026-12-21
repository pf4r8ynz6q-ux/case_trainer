"""Server-Timing header: how long the site and its database took for each request.

Browsers show it in the developer tools (Network, a request, Timing), so a slow Check can be
split into "the site" and "the database" without logging anything. No personal data is in it.
The database time is part of the site's time. On Cloudflare the header also says where the
container is running, to compare with where the database is (docs/WEB.md).
"""
import os
import re
import time

from flask import g

from web import d1


def start():
    """before_request: note the start time and zero the database stopwatch."""
    g.timing_start = time.perf_counter()
    d1.reset_stopwatch()


def place(env=None):
    """"LOCATION, REGION" of the container, from the variables Cloudflare sets in it, or ""."""
    env = os.environ if env is None else env
    names = ("CLOUDFLARE_LOCATION", "CLOUDFLARE_REGION")
    values = (re.sub(r"[^A-Za-z0-9 _-]", "", env.get(name, "")) for name in names)
    return ", ".join(value for value in values if value)


def add_header(response):
    """after_request: Server-Timing: app;dur=…, db;dur=…;desc="N statements"."""
    started = g.get("timing_start")
    if started is None:
        return response
    total = (time.perf_counter() - started) * 1000
    count, spent = d1.stopwatch()
    where = place()
    note = f';desc="container in {where}"' if where else ""
    parts = [f"app;dur={total:.1f}{note}"]
    if count:
        parts.append(f'db;dur={spent * 1000:.1f};desc="{count} D1 statements"')
    response.headers.add("Server-Timing", ", ".join(parts))
    return response


def init_timing(app):
    """Register the two hooks (first, so the time includes everything after them)."""
    app.before_request_funcs.setdefault(None, []).insert(0, start)
    app.after_request(add_header)
