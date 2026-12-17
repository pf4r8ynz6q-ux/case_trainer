"""Authenticator-app codes (RFC 6238 TOTP) with the standard library only."""
import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

STEP, DIGITS = 30, 6


def new_secret():
    """A random 160-bit secret in the base32 form authenticator apps expect."""
    return base64.b32encode(secrets.token_bytes(20)).decode()


def _key(secret):
    """The raw key behind a base32 secret."""
    text = secret.replace(" ", "").upper()
    return base64.b32decode(text + "=" * (-len(text) % 8))


def code_at(secret, counter):
    """The six-digit code for one 30-second time step."""
    digest = hmac.new(_key(secret), struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return f"{value % 10 ** DIGITS:0{DIGITS}d}"


def check(secret, code, last_counter, now=None):
    """The time step a valid code belongs to, or None.

    One step either side of now is accepted (clock drift); a step at or before
    ``last_counter`` is refused, so a code that was already used cannot be used again.
    """
    code = "".join(ch for ch in code if ch.isdigit())
    if len(code) != DIGITS:
        return None
    current = int((time.time() if now is None else now) // STEP)
    for counter in (current - 1, current, current + 1):
        if counter > last_counter and hmac.compare_digest(code_at(secret, counter), code):
            return counter
    return None


def uri(secret, account, issuer):
    """The otpauth:// address for an authenticator app."""
    label = quote(f"{issuer}:{account}")
    return (f"otpauth://totp/{label}?secret={secret}&issuer={quote(issuer)}"
            f"&algorithm=SHA1&digits={DIGITS}&period={STEP}")


def spaced(secret):
    """The secret in groups of four letters, easier to type."""
    return " ".join(secret[i:i + 4] for i in range(0, len(secret), 4))
