"""Entry point for the website: ``python wsgi.py`` (development) or ``gunicorn wsgi:app``."""
import os

from web import create_app

app = create_app()

if __name__ == "__main__":
    os.environ.setdefault("CT_DEV", "1")
    app.config["SESSION_COOKIE_SECURE"] = False  # plain http on localhost
    app.run(host="127.0.0.1", port=5000, debug=False)
