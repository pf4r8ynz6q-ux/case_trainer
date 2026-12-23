"""Case Trainer website: Flask app factory.

Run for development with ``python -m web.wsgi``; see docs/WEB.md for deployment.
"""
import hashlib
import logging
import os
import secrets
from datetime import timedelta
from pathlib import Path

from flask import Flask, redirect, render_template, url_for
from markupsafe import Markup
from werkzeug.middleware.proxy_fix import ProxyFix

from casetrainer import core
from web import (access, account, auth, d1, db, invites, looks, mailer, mailing,
                 notices, panel, passkey, passwords, pwa, quiz, recover, reference, security,
                 switches, timing, turnstile, twofactor, welcome)
from web.catalog import Catalog


# For text boxes that are no login: 1Password, LastPass, Bitwarden and Dashlane leave them alone.
# Without it they take a box above a password for the username.
NO_LOGIN = Markup('data-1p-ignore data-lpignore="true" data-bwignore data-form-type="other"')


def _instance_dir():
    """Folder for the database and the generated secret key (created when first needed)."""
    path = core.BASE / "instance"
    path.mkdir(exist_ok=True)
    return path


def database_path():
    """Where the database lives: CT_DB, else instance/case_trainer.db."""
    return os.environ.get("CT_DB") or str(_instance_dir() / "case_trainer.db")


def _secret_key():
    """The signing key: from the environment, else a random one kept in the instance folder."""
    if os.environ.get("CT_SECRET_KEY"):
        return os.environ["CT_SECRET_KEY"]
    path = _instance_dir() / "secret_key"
    if not path.exists():
        path.write_text(secrets.token_hex(32), encoding="utf-8")
        path.chmod(0o600)
    return path.read_text(encoding="utf-8").strip()


def _version_addresses(app):
    """Add ``?v=<hash>`` to the addresses of static files and the palette (see worker/static.js).

    The browser and Cloudflare may then keep them for a year: a changed file gets a new address.
    """
    seen = {}

    def digest(key, read):
        """A short hash of the content, worked out once per file."""
        if key not in seen:
            seen[key] = hashlib.sha256(read()).hexdigest()[:10]
        return seen[key]

    @app.url_defaults
    def add_version(endpoint, values):
        """Called by ``url_for`` for every address."""
        if endpoint == "palette_css":
            values.setdefault("v", digest("palette", lambda: looks.palette_text().encode()))
        elif endpoint == "static" and "filename" in values:
            path = Path(app.static_folder) / values["filename"]
            if path.is_file():
                values.setdefault("v", digest(str(path), path.read_bytes))


def default_settings():
    """Settings that do not need the disk (environment variables are described in docs/WEB.md)."""
    return {
        "INVITE_CODE": os.environ.get("CT_INVITE_CODE", ""),
        "REGISTRATION": os.environ.get("CT_REGISTRATION", "open"),  # "open" or "closed"
        "SESSION_COOKIE_NAME": "ct_session",
        "SESSION_COOKIE_HTTPONLY": True,
        "SESSION_COOKIE_SAMESITE": "Lax",
        "SESSION_COOKIE_SECURE": os.environ.get("CT_DEV") != "1",
        "PERMANENT_SESSION_LIFETIME": timedelta(days=14),
        "MAX_CONTENT_LENGTH": 64 * 1024,
        "CFG_PATH": None,
        "D1": d1.settings_from_environment(),  # Cloudflare D1 instead of the SQLite file
        "SITE_NAME": os.environ.get("CT_SITE_NAME", "Case Trainer"),
        "BASE_URL": os.environ.get("CT_BASE_URL", ""),  # public address used in e-mailed links
        "TURNSTILE_SITE": os.environ.get("CT_TURNSTILE_SITE_KEY", ""),  # see web/turnstile.py
        "TURNSTILE_SECRET": os.environ.get("CT_TURNSTILE_SECRET", ""),
        "MAILER": None,  # a ``web.mailer.Mailer``; None = chosen from the CT_MAIL* variables
    }


def create_app(overrides=None):
    """Build the site. ``overrides`` replaces settings (used by the tests)."""
    app = Flask(__name__, instance_path=str(core.BASE / "instance"))
    mail_log = logging.getLogger("case_trainer.mail")  # shows up in the container's log
    if not mail_log.handlers:
        mail_log.addHandler(logging.StreamHandler())
    mail_log.setLevel(logging.INFO)
    app.config.update(default_settings())
    app.config.update(overrides or {})
    if not app.config.get("DATABASE") and not app.config["D1"]:
        app.config["DATABASE"] = database_path()
    if not app.config.get("SECRET_KEY"):
        if app.config["D1"] and not os.environ.get("CT_SECRET_KEY"):
            raise RuntimeError("Set CT_SECRET_KEY: with D1 the server's disk is not kept")
        app.config["SECRET_KEY"] = _secret_key()
    if os.environ.get("CT_PROXY") == "1":  # behind Fly.io / nginx: trust one proxy hop
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
    db.init_backend(app.config)
    app.extensions["catalog"] = Catalog(core.Config(app.config["CFG_PATH"]))
    app.extensions["reference"] = reference.ReferenceData(app.extensions["catalog"].cfg)
    app.extensions["welcome"] = welcome.load(app.config["SITE_NAME"])
    app.extensions["mailer"] = app.config["MAILER"] or mailer.from_environment()
    smtp_on = app.extensions["mailer"].mode == "smtp"
    if smtp_on and not app.config["BASE_URL"].startswith("https://"):
        raise RuntimeError("Set CT_BASE_URL to the site's https:// address: e-mailed links use it")
    app.jinja_env.globals.update({  # what every template can use
        "mail_on": mailing.mail_on,
        "no_login": NO_LOGIN,
        "passwords": passwords,
        "access_classes": access.classes,
        "announce_on": access.announce_on,
        "access_colours": access.colours,
        "turnstile": turnstile.widget,
        "switches": switches.current,
        "can_register": switches.can_register,
        "notice_window": notices.window,
        "unread_notices": notices.unread_count,
    })
    app.teardown_appcontext(db.close_db)
    security.init_security(app)
    app.before_request(auth.load_user)
    app.before_request(access.load)
    app.before_request(switches.gate)
    timing.init_timing(app)
    for blueprint in (auth.bp, quiz.bp, account.bp, reference.bp, recover.bp,
                      twofactor.bp, passkey.bp, access.bp, panel.bp, notices.bp, welcome.bp,
                      invites.bp):
        app.register_blueprint(blueprint)

    app.add_url_rule("/palette.css", "palette_css", looks.palette_css)
    app.add_url_rule("/manifest.webmanifest", "manifest", pwa.manifest)
    _version_addresses(app)

    @app.get("/")
    def home():
        """Straight to the quizzes (login first if needed). The site's picture start page is
        the separate home page of the main domain (home/ in this repository)."""
        return redirect(url_for("quiz.menu"))

    @app.errorhandler(400)
    @app.errorhandler(403)
    @app.errorhandler(404)
    @app.errorhandler(413)
    def problem(error):
        """A plain page for common HTTP errors."""
        return render_template("message.html", title=f"{error.code} {error.name}",
                               text=error.description), error.code

    return app
