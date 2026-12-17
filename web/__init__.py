"""Case Trainer website: Flask app factory.

Run for development with ``python wsgi.py``; see README_WEB.md for deployment.
"""
import os
import secrets
from datetime import timedelta

from flask import Flask, g, redirect, render_template, url_for
from werkzeug.middleware.proxy_fix import ProxyFix

import core
from web import account, auth, db, quiz, reference, security
from web.catalog import Catalog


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


def default_settings():
    """Settings that do not need the disk (environment variables are described in README_WEB)."""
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
    }


def create_app(overrides=None):
    """Build the site. ``overrides`` replaces settings (used by the tests)."""
    app = Flask(__name__, instance_path=str(core.BASE / "instance"))
    app.config.update(default_settings())
    app.config.update(overrides or {})
    if not app.config.get("DATABASE"):
        app.config["DATABASE"] = database_path()
    if not app.config.get("SECRET_KEY"):
        app.config["SECRET_KEY"] = _secret_key()
    if os.environ.get("CT_PROXY") == "1":  # behind Fly.io / nginx: trust one proxy hop
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
    db.init_db(app.config["DATABASE"])
    app.extensions["catalog"] = Catalog(core.Config(app.config["CFG_PATH"]))
    app.extensions["reference"] = reference.ReferenceData(app.extensions["catalog"].cfg)
    app.teardown_appcontext(db.close_db)
    security.init_security(app)
    app.before_request(auth.load_user)
    for blueprint in (auth.bp, quiz.bp, account.bp, reference.bp):
        app.register_blueprint(blueprint)

    app.add_url_rule("/palette.css", "palette_css", reference.palette_css)

    @app.get("/")
    def home():
        """Send visitors to the quizzes or to the login page."""
        return redirect(url_for("quiz.menu" if g.user else "auth.login"))

    @app.errorhandler(400)
    @app.errorhandler(403)
    @app.errorhandler(404)
    @app.errorhandler(413)
    def problem(error):
        """A plain page for common HTTP errors."""
        return render_template("message.html", title=f"{error.code} {error.name}",
                               text=error.description), error.code

    return app
