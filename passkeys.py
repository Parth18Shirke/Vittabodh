"""Signing in with a fingerprint, a face or the device's PIN (a passkey).

The fingerprint never leaves the device. It only unlocks a private key there, which signs a one-time code from us.
We keep the public key, which can check that signature and do nothing else. A key works only for this app's own address,
so a fake copy of the site cannot use it.

The one-time codes wait in memory, so the app must run as one server process.
"""
import json
import os
import re
import secrets
import threading
from time import monotonic as clock
from urllib.parse import urlsplit

import webauthn
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url
from webauthn.helpers.exceptions import WebAuthnException
from webauthn.helpers.structs import (
    AuthenticatorAttachment, AuthenticatorSelectionCriteria, PublicKeyCredentialDescriptor, ResidentKeyRequirement,
    UserVerificationRequirement,
)

import store

SECONDS = 120  # how long a one-time code works
MOST_WAITING = 10_000
waiting = {}  # one-time code: (who it is for, when it ends), oldest first
lock = threading.Lock()


class Refused(Exception):
    pass


def site():
    """The address people open, and the name keys are tied to."""
    origin = (os.environ.get("APP_ORIGIN") or f"http://localhost:{os.environ.get('PORT') or 5000}").rstrip("/")
    return origin, urlsplit(origin).hostname


def new_challenge(uid=None):
    code, now = secrets.token_bytes(32), clock()
    with lock:
        while waiting and (len(waiting) >= MOST_WAITING or next(iter(waiting.values()))[1] < now):
            del waiting[next(iter(waiting))]
        waiting[code] = (uid, now + SECONDS)
    return code


def take_challenge(answer, uid=None):
    """The code this answer was made for. It must be ours, made for this person, still fresh, and never used before."""
    try:
        code = base64url_to_bytes(json.loads(base64url_to_bytes(answer["response"]["clientDataJSON"]))["challenge"])
    except (KeyError, TypeError, ValueError, AttributeError) as error:
        raise Refused("unreadable") from error
    with lock:
        owner, ends = waiting.pop(code, (None, None))
    if ends is None or ends < clock() or owner != uid:
        raise Refused("unknown, used or expired code")
    return code


def enrol_options(uid, name):
    """What the browser needs to make a key for this signed-in person."""
    options = webauthn.generate_registration_options(
        rp_id=site()[1], rp_name="VittaBodha", user_id=uid.encode(), user_name=name, user_display_name=name,
        challenge=new_challenge(uid), timeout=SECONDS * 1000,
        authenticator_selection=AuthenticatorSelectionCriteria(
            authenticator_attachment=AuthenticatorAttachment.PLATFORM, resident_key=ResidentKeyRequirement.REQUIRED,
            require_resident_key=True, user_verification=UserVerificationRequirement.REQUIRED),
        exclude_credentials=[PublicKeyCredentialDescriptor(id=base64url_to_bytes(key)) for key in store.passkeys(uid)],
    )
    return json.loads(webauthn.options_to_json(options))


def enrol(uid, answer):
    code = take_challenge(answer, uid)
    origin, name = site()
    try:
        made = webauthn.verify_registration_response(
            credential=answer, expected_challenge=code, expected_origin=origin, expected_rp_id=name, require_user_verification=True)
    except WebAuthnException as error:
        raise Refused(str(error)) from error
    store.add_passkey(bytes_to_base64url(made.credential_id), uid, made.credential_public_key, made.sign_count)


def sign_in_options():
    options = webauthn.generate_authentication_options(
        rp_id=site()[1], challenge=new_challenge(), timeout=SECONDS * 1000, user_verification=UserVerificationRequirement.REQUIRED)
    return json.loads(webauthn.options_to_json(options))


def sign_in(answer):
    """The id of the person whose key signed our code, or Refused."""
    code = take_challenge(answer)
    key = answer.get("id")
    row = store.passkey(key) if isinstance(key, str) and re.fullmatch(r"[\w-]{16,1400}", key, re.ASCII) else None
    if row is None:
        raise Refused("unknown key")
    origin, name = site()
    try:
        checked = webauthn.verify_authentication_response(
            credential=answer, expected_challenge=code, expected_origin=origin, expected_rp_id=name, require_user_verification=True,
            credential_public_key=row["public_key"], credential_current_sign_count=row["count"])
    except WebAuthnException as error:
        raise Refused(str(error)) from error
    store.used_passkey(key, checked.new_sign_count)
    return row["uid"]
