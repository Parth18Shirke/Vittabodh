"""Past assessments in Firestore. Only the server reads or writes them (see firestore.rules).

A row holds the user's id, the seven answers and the result. Never a name or an email.
"""
import os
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


def rows(query):
    try:
        return [snapshot.to_dict() for snapshot in query.stream(timeout=TIMEOUT)]
    except (GoogleAPIError, GoogleAuthError) as error:
        raise Unavailable("Firestore could not be read") from error


def save(uid, application, result):
    row = {
        "uid": uid, "created": SERVER_TIMESTAMP, "application": application,
        "risk": result["risk"], "decision": result["decision"], "elrs": result["elrs"]["total"],
    }
    try:
        client().collection("assessments").add(row, timeout=TIMEOUT)
    except (GoogleAPIError, GoogleAuthError) as error:
        raise Unavailable("Firestore could not be written") from error


def history(uid, limit=50):
    """This user's rows, newest first. Sorted here so Firestore needs no extra index."""
    mine = rows(client().collection("assessments").where(filter=FieldFilter("uid", "==", uid)))
    return sorted(mine, key=lambda row: row["created"], reverse=True)[:limit]


def latest(limit=1000):
    """Everyone's newest rows. Only for the admin totals."""
    return rows(client().collection("assessments").order_by("created", direction="DESCENDING").limit(limit))
