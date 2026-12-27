"""Stand-ins for things outside this project: Firestore and a device with a fingerprint reader."""
import base64
import hashlib
import json
import os
from datetime import datetime, timedelta, timezone

import cbor2
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from google.api_core.exceptions import AlreadyExists

import store


class FakeFirestore:
    """The few Firestore calls store.py makes, kept in memory."""

    def __init__(self):
        self.tables = {}

    @property
    def rows(self):
        return list(self.tables.get("assessments", {}).values())

    def collection(self, name):
        return Query(self, name)

    def batch(self):
        return Batch()


class Query:
    def __init__(self, database, name, found=None):
        self.database, self.name, self.table = database, name, database.tables.setdefault(name, {})
        self.found = self.table if found is None else found

    def add(self, row, timeout):
        self.document(os.urandom(8).hex()).create(row, timeout)

    def document(self, key):
        assert "/" not in key
        return Document(self.table, key)

    def where(self, filter):
        return Query(self.database, self.name, {k: r for k, r in self.found.items() if r[filter.field_path] == filter.value})

    def order_by(self, field, direction):
        assert direction == "DESCENDING"
        return Query(self.database, self.name, dict(sorted(self.found.items(), key=lambda item: item[1][field], reverse=True)))

    def limit(self, n):
        return Query(self.database, self.name, dict(list(self.found.items())[:n]))

    def stream(self, timeout):
        return [Document(self.table, key).get(timeout) for key in self.found]


class Document:
    def __init__(self, table, key):
        self.table, self.id, self.reference = table, key, self

    def get(self, timeout):
        self.exists = self.id in self.table
        return self

    def to_dict(self):
        return dict(self.table[self.id])

    def create(self, row, timeout):
        if self.id in self.table:
            raise AlreadyExists(self.id)
        self.set(row, timeout)

    def set(self, row, timeout):
        clock = datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(minutes=len(self.table))
        self.table[self.id] = {k: clock if v is store.SERVER_TIMESTAMP else v for k, v in row.items()}

    def update(self, changes, timeout):
        self.table[self.id].update(changes)


class Batch:
    def __init__(self):
        self.doomed = []

    def delete(self, document):
        self.doomed.append(document)

    def commit(self, timeout):
        assert len(self.doomed) <= 500  # Firestore's own limit
        for document in self.doomed:
            del document.table[document.id]


def text(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


class Device:
    """A phone or laptop with a fingerprint reader. The keys and signatures are real."""

    def __init__(self, origin="http://localhost:5000", finger_checked=True, counts=True):
        self.origin, self.finger_checked, self.counts, self.count = origin, finger_checked, counts, 0
        self.key, self.id = ec.generate_private_key(ec.SECP256R1()), os.urandom(16)

    def signed_data(self, kind, options, extra=b""):
        client = json.dumps({"type": kind, "challenge": options["challenge"], "origin": self.origin}).encode()
        flags = 0x01 | (0x04 if self.finger_checked else 0) | (0x40 if extra else 0)
        site = hashlib.sha256(self.origin.split("//")[1].split(":")[0].encode()).digest()
        return client, site + bytes([flags]) + self.count.to_bytes(4, "big") + extra

    def enrol(self, options):
        point = self.key.public_key().public_numbers()
        public = cbor2.dumps({1: 2, 3: -7, -1: 1, -2: point.x.to_bytes(32, "big"), -3: point.y.to_bytes(32, "big")})
        client, data = self.signed_data("webauthn.create", options, bytes(16) + len(self.id).to_bytes(2, "big") + self.id + public)
        proof = cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": data})
        return {"id": text(self.id), "rawId": text(self.id), "type": "public-key",
                "response": {"clientDataJSON": text(client), "attestationObject": text(proof)}}

    def sign_in(self, options):
        self.count += self.counts  # phones that copy keys between devices always say 0
        client, data = self.signed_data("webauthn.get", options)
        signature = self.key.sign(data + hashlib.sha256(client).digest(), ec.ECDSA(hashes.SHA256()))
        return {"id": text(self.id), "rawId": text(self.id), "type": "public-key",
                "response": {"clientDataJSON": text(client), "authenticatorData": text(data), "signature": text(signature)}}
