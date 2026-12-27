"""What the app keeps in Firestore. Only the server reads or writes it (see firestore.rules).

An assessment holds the user's id, the seven answers and the result. A passkey holds the user's id and a public key.
Never a name, an email or a fingerprint. If you store anything more, say so in templates/privacy.html.
"""
import os
from contextlib import contextmanager
from functools import lru_cache

from firebase_admin import firestore
from google.api_core.exceptions import GoogleAPIError
from google.auth.exceptions import GoogleAuthError
from google.cloud.firestore_v1 import SERVER_TIMESTAMP, FieldFilter

from auth import firebase_app

TIMEOUT = 5  # seconds. A slow database must not hold back a decision for long.


class Unavailable(Exception):
    pass


@lru_cache
def client():
    if not os.environ.get("FIREBASE_SERVICE_ACCOUNT_PATH"):
        raise Unavailable("FIREBASE_SERVICE_ACCOUNT_PATH is not set")
    try:
        return firestore.client(firebase_app())
    except (OSError, ValueError) as error:
        raise Unavailable("the service account file could not be used") from error


@contextmanager
def reaching_firestore():
    try:
        yield
    except (GoogleAPIError, GoogleAuthError) as error:
        raise Unavailable("Firestore did not do what we asked") from error


def rows(query):
    with reaching_firestore():
        return [snapshot.to_dict() for snapshot in query.stream(timeout=TIMEOUT)]


def owned_by(uid, collection):
    return client().collection(collection).where(filter=FieldFilter("uid", "==", uid))


def save(uid, application, result):
    row = {
        "uid": uid, "created": SERVER_TIMESTAMP, "application": application,
        "risk": result["risk"], "decision": result["decision"], "elrs": result["elrs"]["total"],
    }
    with reaching_firestore():
        client().collection("assessments").add(row, timeout=TIMEOUT)


def history(uid, limit=50):
    """This user's rows, newest first. Sorted here so Firestore needs no extra index."""
    return sorted(rows(owned_by(uid, "assessments")), key=lambda row: row["created"], reverse=True)[:limit]


def latest(limit=1000):
    """Everyone's newest rows. Only for the admin totals."""
    return rows(client().collection("assessments").order_by("created", direction="DESCENDING").limit(limit))


def delete_all(collection, uid):
    """Delete everything this person has in a collection, and return how many rows that was."""
    deleted = 0
    with reaching_firestore():
        while found := list(owned_by(uid, collection).limit(500).stream(timeout=TIMEOUT)):  # one batch may delete 500 at most
            batch = client().batch()
            for snapshot in found:
                batch.delete(snapshot.reference)
            batch.commit(timeout=TIMEOUT)
            deleted += len(found)
    return deleted


def passkeys(uid):
    """The ids of this person's fingerprint keys."""
    with reaching_firestore():
        return [snapshot.id for snapshot in owned_by(uid, "passkeys").stream(timeout=TIMEOUT)]


def passkey(key):
    with reaching_firestore():
        snapshot = client().collection("passkeys").document(key).get(timeout=TIMEOUT)
    return snapshot.to_dict() if snapshot.exists else None


def add_passkey(key, uid, public_key, count):
    """Create, never overwrite: nobody can take over a key that already belongs to someone."""
    row = {"uid": uid, "public_key": public_key, "count": count, "created": SERVER_TIMESTAMP}
    with reaching_firestore():
        client().collection("passkeys").document(key).create(row, timeout=TIMEOUT)


def used_passkey(key, count):
    with reaching_firestore():
        client().collection("passkeys").document(key).update({"count": count}, timeout=TIMEOUT)
