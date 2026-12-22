"""Sign-in with a passkey (WebAuthn): Face ID, fingerprint or device PIN.

Sign-in only: the password stays the way in. The phone checks its owner on the device and signs a
one-time challenge; the site checks that signature with the public key it stored when the passkey
was added. No biometric data reaches the site or the database. The checks are done by the
``webauthn`` library (py_webauthn, listed in web/requirements.txt).
"""
import time
from datetime import datetime
from urllib.parse import urlsplit

from flask import (Blueprint, Response, current_app, flash, g, jsonify, redirect, request,
                   session, url_for)
from webauthn import (generate_authentication_options, generate_registration_options,
                      options_to_json, verify_authentication_response,
                      verify_registration_response)
from webauthn.helpers import (base64url_to_bytes, bytes_to_base64url,
                              parse_authentication_credential_json,
                              parse_registration_credential_json)
from webauthn.helpers.exceptions import (InvalidAuthenticationResponse, InvalidJSONStructure,
                                         InvalidRegistrationResponse)
from webauthn.helpers.structs import (AuthenticatorSelectionCriteria,
                                      PublicKeyCredentialDescriptor, ResidentKeyRequirement,
                                      UserVerificationRequirement)
from werkzeug.security import check_password_hash

from web import mailing
from web.auth import (PROVE_FIRST, log_in, login_required, must_prove, refusal,
                      safe_next)
from web.db import get_repo

bp = Blueprint("passkey", __name__)
CHALLENGE = "passkey_challenge"  # the session's one open challenge: kind, value, time
CHALLENGE_SECONDS = 5 * 60
MAX_PASSKEYS = 10
SITE_NAME = "Case Trainer"
ONE_AT_A_TIME = "Turn two-factor login off first. Only one of the two can be on."
SIGN_IN_FAILED = "The passkey did not work. Use your password."
# what a bad or forged answer raises, from the library or from reading the request
REFUSED = (InvalidAuthenticationResponse, InvalidJSONStructure, InvalidRegistrationResponse,
           KeyError, TypeError, ValueError)


def _site():
    """(rp_id, origin) of this site: from CT_BASE_URL, so a forged Host header changes nothing."""
    base = current_app.config["BASE_URL"] or request.host_url.rstrip("/")
    parts = urlsplit(base)
    return parts.hostname, f"{parts.scheme}://{parts.netloc}"


def _json(options):
    """The library's options as JSON for the browser."""
    return Response(options_to_json(options), mimetype="application/json")


def _fail(message, status=400):
    """A JSON error the page shows under its button."""
    return jsonify(error=message), status


def _remember(kind, challenge):
    """Keep the challenge in the session; only one is open at a time."""
    session[CHALLENGE] = {"kind": kind, "value": bytes_to_base64url(challenge), "time": time.time()}


def _open_challenge(kind):
    """The open challenge, used up by this call. None if it is missing, old or of another kind."""
    pending = session.pop(CHALLENGE, None)
    if not pending or pending.get("kind") != kind:
        return None
    if time.time() - pending.get("time", 0) > CHALLENGE_SECONDS:
        return None
    return base64url_to_bytes(pending["value"])


def counter_moved_on(stored, new):
    """A passkey that counts its uses must count up; a counter that stands still or goes back
    means the key may have been copied. Counters that stay at zero are fine (Apple does that)."""
    if stored or new:
        return new > stored
    return True


def _cannot_add():
    """Why this account may not add a device now, or None."""
    if must_prove(g.user):
        return PROVE_FIRST
    if g.user["totp_enabled"]:
        return ONE_AT_A_TIME
    if len(get_repo().passkeys.for_user(g.user["id"])) >= MAX_PASSKEYS:
        return f"You can add up to {MAX_PASSKEYS} devices. Remove one first."
    return None


@bp.post("/account/passkey/options")
@login_required
def add_options():
    """Step 1 of adding Face ID to this account: the password is checked, then the browser gets
    the options for a new passkey."""
    if not check_password_hash(g.user["pw_hash"], request.form.get("current", "")):
        return _fail("The password is not right.")
    problem = _cannot_add()
    if problem:
        return _fail(problem, 403)
    existing = get_repo().passkeys.for_user(g.user["id"])
    rp_id, _ = _site()
    options = generate_registration_options(
        rp_id=rp_id, rp_name=SITE_NAME, user_id=str(g.user["id"]).encode(),
        user_name=g.user["username"], user_display_name=g.user["username"],
        exclude_credentials=[PublicKeyCredentialDescriptor(id=base64url_to_bytes(row["cred_id"]))
                             for row in existing],
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.REQUIRED,
            user_verification=UserVerificationRequirement.REQUIRED))
    _remember("add", options.challenge)
    return _json(options)


@bp.post("/account/passkey")
@login_required
def add():
    """Step 2 of adding Face ID: the new passkey's answer is checked and its public key kept."""
    challenge = _open_challenge("add")
    if challenge is None:
        return _fail("That took too long. Try again.")
    problem = _cannot_add()
    if problem:
        return _fail(problem, 403)
    rp_id, origin = _site()
    try:
        verified = verify_registration_response(
            credential=parse_registration_credential_json(request.form.get("credential", "")),
            expected_challenge=challenge, expected_rp_id=rp_id, expected_origin=origin,
            require_user_verification=True)
    except REFUSED:
        return _fail("The device did not confirm it was you. Try again.")
    now = datetime.now()
    get_repo().passkeys.add(g.user["id"], {
        "cred_id": bytes_to_base64url(verified.credential_id),
        "public_key": bytes_to_base64url(verified.credential_public_key),
        "sign_count": verified.sign_count, "name": f"Added {now:%d %b %Y}",
        "created": now.isoformat()})
    session["strong"] = True  # the device just confirmed its owner
    mailing.notify(g.user, "A passkey was added", [
        "A device can now sign in to your account with a passkey "
        "(Face ID, fingerprint or device PIN)."])
    flash("The passkey is set up on this device.", "info")
    return jsonify(ok=True)


@bp.post("/login/passkey/options")
def login_options():
    """Start signing in with Face ID: the browser offers the passkeys saved for this site."""
    rp_id, _ = _site()
    options = generate_authentication_options(
        rp_id=rp_id, user_verification=UserVerificationRequirement.REQUIRED)
    _remember("login", options.challenge)
    return _json(options)


@bp.post("/login/passkey")
def login_verify():
    """Finish signing in with Face ID: the answer must match a stored passkey and the challenge."""
    challenge = _open_challenge("login")
    if challenge is None:
        return _fail("That took too long. Try again.", 401)
    try:
        credential = parse_authentication_credential_json(request.form.get("credential", ""))
    except REFUSED:
        return _fail(SIGN_IN_FAILED, 401)
    row = get_repo().passkeys.by_credential(bytes_to_base64url(credential.raw_id))
    user = get_repo().users.by_id(row["user_id"]) if row else None
    if user is None:
        return _fail(SIGN_IN_FAILED, 401)
    rp_id, origin = _site()
    try:
        verified = verify_authentication_response(
            credential=credential, expected_challenge=challenge, expected_rp_id=rp_id,
            expected_origin=origin, credential_public_key=base64url_to_bytes(row["public_key"]),
            credential_current_sign_count=row["sign_count"], require_user_verification=True)
        if not counter_moved_on(row["sign_count"], verified.new_sign_count):
            raise ValueError("the passkey's counter did not move on")
    except REFUSED:
        return _fail(SIGN_IN_FAILED, 401)
    get_repo().passkeys.set_sign_count(row["id"], verified.new_sign_count)
    problem = refusal(user)
    if problem:
        return _fail(problem, 403)
    log_in(user, strong=True)
    mailing.login_alert(user)
    return jsonify(next=safe_next(request.args.get("next")))


@bp.post("/account/passkey/off")
@login_required
def turn_off():
    """Switch Face ID sign-in off: forget every device. The password still signs in."""
    if must_prove(g.user):
        flash(PROVE_FIRST, "error")
    else:
        get_repo().passkeys.delete_all(g.user["id"])
        mailing.notify(g.user, "Passkey sign-in was switched off", [
            "No device can sign in to your account with a passkey any more."])
        flash("Passkeys are off. You can delete the passkey from your password app, too.", "info")
    return redirect(url_for("account.security"))


@bp.post("/account/passkey/<int:key_id>/delete")
@login_required
def remove(key_id):
    """Forget one device. The password still signs in, so nobody is locked out."""
    if must_prove(g.user):
        flash(PROVE_FIRST, "error")
    else:
        get_repo().passkeys.delete(g.user["id"], key_id)
        flash("The passkey of that device was removed.", "info")
    return redirect(url_for("account.security"))
