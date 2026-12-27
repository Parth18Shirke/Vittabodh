"""Who is calling? Firebase signs a token in the browser and this file checks it on the server.

Make someone an admin (needs the service account file). They must sign out and in again afterwards:

    python auth.py admin someone@example.com
    python auth.py not-admin someone@example.com
"""
import os
import sys
from functools import lru_cache

import firebase_admin
from firebase_admin import auth as firebase_auth
from firebase_admin import credentials
from google.auth.credentials import AnonymousCredentials


class NotSignedIn(Exception):
    pass


class NoServiceAccount(credentials.Base):
    """Checking a token only needs Google's public keys, so signing in works without a service account."""

    def get_credential(self):
        return AnonymousCredentials()


@lru_cache
def firebase_app():
    path = os.environ.get("FIREBASE_SERVICE_ACCOUNT_PATH")
    credential = credentials.Certificate(path) if path else NoServiceAccount()
    return firebase_admin.initialize_app(credential, {"projectId": os.environ["FIREBASE_PROJECT_ID"]})


def verify(token):
    """Return what Google signed about this user, or raise NotSignedIn."""
    firebase = firebase_app()  # outside the try: a broken setup must not look like a bad login
    try:
        return firebase_auth.verify_id_token(token, firebase, clock_skew_seconds=10)
    except (firebase_auth.InvalidIdTokenError, ValueError) as error:  # expired tokens are InvalidIdTokenError too
        raise NotSignedIn from error


def is_admin(claims):
    return claims.get("admin") is True


def login_token(uid):
    """A pass the browser swaps for a normal sign-in. Used after a fingerprint has been checked."""
    try:
        blocked = firebase_auth.get_user(uid, firebase_app()).disabled
    except firebase_auth.UserNotFoundError as error:  # without this check Firebase would bring a deleted account back
        raise NotSignedIn from error
    if blocked:
        raise NotSignedIn
    return firebase_auth.create_custom_token(uid, app=firebase_app()).decode()


def delete_user(uid):
    try:
        firebase_auth.delete_user(uid, firebase_app())
    except firebase_auth.UserNotFoundError:
        pass  # already gone, which is what was asked for


if __name__ == "__main__":
    from dotenv import load_dotenv

    load_dotenv()
    if len(sys.argv) != 3 or sys.argv[1] not in ("admin", "not-admin"):
        sys.exit(__doc__)
    if not os.environ.get("FIREBASE_SERVICE_ACCOUNT_PATH"):
        sys.exit("Set FIREBASE_SERVICE_ACCOUNT_PATH in .env first.")
    user = firebase_auth.get_user_by_email(sys.argv[2], firebase_app())
    firebase_auth.set_custom_user_claims(user.uid, {"admin": True} if sys.argv[1] == "admin" else None, firebase_app())
    print(f"Done: {sys.argv[2]} is {'now' if sys.argv[1] == 'admin' else 'no longer'} an admin. They must sign in again.")
