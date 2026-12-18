"""Sending plain-text e-mail: SMTP in production, the console in development, a list in tests."""
import logging
import os
import re
import smtplib
import ssl
import threading
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

log = logging.getLogger("case_trainer.mail")
ADDRESS_RE = re.compile(r"^[^@\s<>,;:\"'()\[\]\\]{1,64}@[A-Za-z0-9.-]{1,190}\.[A-Za-z]{2,}$")


def valid_address(text):
    """True for a plausible single e-mail address (no spaces, quotes or line breaks)."""
    return bool(text) and len(text) <= 254 and bool(ADDRESS_RE.match(text))


class Mailer:
    """Builds and sends messages. ``mode`` is 'smtp', 'console', 'memory' or 'off'."""

    def __init__(self, mode="off", smtp=None, sender=""):
        """``smtp`` is a dict with host, port, user and password (only for mode 'smtp')."""
        self.mode = mode
        self.smtp = smtp or {}
        self.sender = sender
        self.outbox = []  # mode 'memory': every message sent, for the tests

    def build(self, recipient, subject, body):
        """The finished message (headers reject line breaks, so addresses cannot inject any)."""
        message = EmailMessage()
        message["From"] = self.sender or "case-trainer@localhost"
        message["To"] = recipient
        message["Subject"] = subject
        message["Date"] = formatdate(localtime=False)
        message["Message-ID"] = make_msgid(domain="case-trainer")
        message.set_content(body)
        return message

    def send(self, recipient, subject, body):
        """Send a message; SMTP runs in a background thread so a page never waits for it."""
        if self.mode == "off" or not valid_address(recipient):
            return
        message = self.build(recipient, subject, body)
        log.info("mail queued (%s): %s", self.mode, subject)
        if self.mode == "memory":
            self.outbox.append({"to": recipient, "subject": subject, "body": body})
        elif self.mode == "console":
            print(f"\n--- mail to {recipient} ---\nSubject: {subject}\n\n{body}\n---", flush=True)
        else:
            threading.Thread(target=self._deliver, args=(message,), daemon=True).start()

    def _deliver(self, message):
        """Hand a message to the SMTP server (port 465 = TLS from the start, else STARTTLS)."""
        host, port = self.smtp["host"], int(self.smtp.get("port") or 465)
        context = ssl.create_default_context()
        try:
            if port == 465:
                server = smtplib.SMTP_SSL(host, port, context=context, timeout=20)
            else:
                server = smtplib.SMTP(host, port, timeout=20)
                server.starttls(context=context)
            with server:
                if self.smtp.get("user"):
                    server.login(self.smtp["user"], self.smtp.get("password", ""))
                server.send_message(message)
            log.info("mail delivered: %s", message["Subject"])
        except (OSError, smtplib.SMTPException) as error:
            # The message (it holds a secret link) and the password are never logged
            reason = str(getattr(error, "smtp_error", b"") or b"")[:200]
            log.error("mail delivery failed: %s %s %s", type(error).__name__,
                      getattr(error, "smtp_code", ""), reason)


def from_environment(env=None):
    """Choose the mailer from CT_MAIL / CT_SMTP_* / CT_MAIL_FROM (see docs/WEB.md)."""
    env = os.environ if env is None else env
    sender = env.get("CT_MAIL_FROM", "")
    mode = env.get("CT_MAIL") or ("smtp" if env.get("CT_SMTP_HOST") else "off")
    if mode == "off":
        return Mailer("off")
    smtp = {"host": env.get("CT_SMTP_HOST", ""), "port": env.get("CT_SMTP_PORT", "465"),
            "user": env.get("CT_SMTP_USER", ""), "password": env.get("CT_SMTP_PASSWORD", "")}
    if mode == "smtp" and not (smtp["host"] and valid_address(sender)):
        raise RuntimeError("CT_SMTP_HOST and a valid CT_MAIL_FROM are needed to send e-mail")
    return Mailer(mode, smtp, sender)
