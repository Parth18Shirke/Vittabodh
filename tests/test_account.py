"""Privacy and sign-in: deleting your data, checking the email, and signing in with a fingerprint."""
import os
import time
from types import SimpleNamespace

import pytest

import auth
import passkeys
import store
from tests.fakes import Device
from tests.test_app import PEOPLE, call, client, database  # noqa: F401  (the fixtures)
from tests.test_scoring import TYPICAL

REAL_LOGIN_TOKEN = auth.login_token


@pytest.fixture(autouse=True)
def firebase(monkeypatch):
    """Records what would be asked of Firebase itself."""
    asked = []
    monkeypatch.setattr(auth, "delete_user", lambda uid: asked.append(("delete", uid)))
    monkeypatch.setattr(auth, "login_token", lambda uid: asked.append(("login", uid)) or f"login-{uid}")
    monkeypatch.delenv("APP_ORIGIN", raising=False)
    monkeypatch.delenv("PORT", raising=False)
    passkeys.waiting.clear()
    return asked


def down():
    raise store.Unavailable("no service account")


def enrol(client, device, token="asha-token"):
    options = call(client, "POST", "/api/passkeys/options", {}, token).json
    return call(client, "POST", "/api/passkeys", device.enrol(options), token)


def sign_in(client, device, options=None):
    options = options or client.post("/login/passkey/options", json={}).json
    return client.post("/login/passkey", json=device.sign_in(options))


# --- email check ---

@pytest.mark.parametrize("checked", [False, None, "true", 1])
def test_an_unchecked_email_cannot_use_the_app(client, database, monkeypatch, checked):
    monkeypatch.setitem(PEOPLE, "new-token", {"uid": "new", "email": "typo@example.com", "email_verified": checked})
    for method, path in (("POST", "/api/assess"), ("GET", "/api/history"), ("POST", "/api/passkeys/options")):
        reply = call(client, method, path, TYPICAL if method == "POST" else None, "new-token")
        assert reply.status_code == 403 and reply.json["reason"] == "check_email"
    assert database.rows == []


# --- deleting ---

def test_deleting_history_removes_all_of_yours_and_nobody_elses(client, database):
    for _ in range(3):
        call(client, "POST", "/api/assess", TYPICAL)
    call(client, "POST", "/api/assess", TYPICAL, "ben-token")
    assert call(client, "DELETE", "/api/history").json == {"deleted": 3}
    assert [row["uid"] for row in database.rows] == ["ben"]
    assert call(client, "GET", "/api/history").json["assessments"] == []


def test_a_very_long_history_is_deleted_completely(database):
    for n in range(1050):
        database.collection("assessments").document(f"row{n}").create({"uid": "asha"}, 5)
    assert store.delete_all("assessments", "asha") == 1050
    assert database.rows == []


def test_deleting_the_account_removes_history_fingerprints_and_login(client, database, firebase):
    device = Device()
    enrol(client, device)
    call(client, "POST", "/api/assess", TYPICAL)
    call(client, "POST", "/api/assess", TYPICAL, "ben-token")
    assert call(client, "DELETE", "/api/account").status_code == 200
    assert [row["uid"] for row in database.rows] == ["ben"]
    assert database.tables["passkeys"] == {}
    assert firebase == [("delete", "asha")]
    assert sign_in(client, device).status_code == 401


@pytest.mark.parametrize("signed_in", [time.time() - 700, 0])
@pytest.mark.parametrize("method, path", [("DELETE", "/api/account"), ("POST", "/api/passkeys/options")])
def test_deleting_the_account_or_adding_a_key_needs_a_recent_sign_in(client, database, firebase, monkeypatch, method, path, signed_in):
    monkeypatch.setitem(PEOPLE, "asha-token", {**PEOPLE["asha-token"], "auth_time": signed_in})
    call(client, "POST", "/api/assess", TYPICAL)
    reply = call(client, method, path)
    assert reply.status_code == 403 and reply.json["reason"] == "sign_in_again"
    assert len(database.rows) == 1 and firebase == [] and not passkeys.waiting


def test_nothing_claims_to_be_deleted_when_storage_is_down(client, firebase, monkeypatch):
    monkeypatch.setattr(store, "client", down)
    for path in ("/api/history", "/api/account", "/api/passkeys"):
        assert call(client, "DELETE", path).status_code == 503
    assert firebase == []  # the login stays, so the person can come back and try again


# --- fingerprint sign-in ---

def test_a_fingerprint_turned_on_while_signed_in_signs_you_in_later(client, firebase):
    device = Device()
    assert call(client, "GET", "/api/account").json == {"passkeys": 0}
    assert enrol(client, device).status_code == 200
    assert call(client, "GET", "/api/account").json == {"passkeys": 1}
    for _ in range(2):
        reply = sign_in(client, device)
        assert reply.status_code == 200 and reply.json == {"token": "login-asha"}
    assert firebase == [("login", "asha")] * 2


def test_what_is_stored_is_a_public_key_and_no_personal_details(client, database):
    enrol(client, Device())
    row, = database.tables["passkeys"].values()
    assert set(row) == {"uid", "public_key", "count", "created"}
    assert "example.com" not in str(row)


def test_the_device_must_check_the_finger(client, database):
    options = call(client, "POST", "/api/passkeys/options", {}).json
    assert options["authenticatorSelection"] == {
        "authenticatorAttachment": "platform", "residentKey": "required", "requireResidentKey": True, "userVerification": "required"}
    assert enrol(client, Device(finger_checked=False)).status_code == 400
    device = Device()
    enrol(client, device)
    device.finger_checked = False
    assert sign_in(client, device).status_code == 401


def test_an_unknown_device_or_a_wrong_key_is_refused(client, firebase):
    device, thief = Device(), Device()
    enrol(client, device)
    assert sign_in(client, thief).status_code == 401
    thief.id = device.id  # knows whose key to name, but cannot sign with it
    assert sign_in(client, thief).status_code == 401
    assert firebase == []


@pytest.mark.parametrize("counts", [True, False])
def test_a_sign_in_cannot_be_replayed(client, counts):
    device = Device(counts=counts)
    enrol(client, device)
    options = client.post("/login/passkey/options", json={}).json
    answer = device.sign_in(options)
    assert client.post("/login/passkey", json=answer).status_code == 200
    assert client.post("/login/passkey", json=answer).status_code == 401


def test_a_code_expires_and_must_come_from_us(client, monkeypatch):
    device = Device()
    enrol(client, device)
    options = client.post("/login/passkey/options", json={}).json
    monkeypatch.setattr(passkeys, "clock", lambda: time.monotonic() + passkeys.SECONDS + 1)
    assert sign_in(client, device, options).status_code == 401
    assert sign_in(client, device, {"challenge": "bWFkZS11cC1jb2Rl"}).status_code == 401


def test_a_fake_copy_of_the_site_cannot_use_the_fingerprint(client):
    device = Device()
    enrol(client, device)
    device.origin = "https://vittabodha.example"
    assert sign_in(client, device).status_code == 401
    assert enrol(client, Device(origin="https://vittabodha.example")).status_code == 400


def test_a_code_made_for_one_person_does_not_work_for_another(client, database):
    options = call(client, "POST", "/api/passkeys/options", {}, "ben-token").json
    assert call(client, "POST", "/api/passkeys", Device().enrol(options), "asha-token").status_code == 400
    login = client.post("/login/passkey/options", json={}).json
    assert call(client, "POST", "/api/passkeys", Device().enrol(login), "asha-token").status_code == 400
    assert not database.tables.get("passkeys")


def test_nobody_can_take_over_a_key_that_belongs_to_someone(client, firebase):
    mine, copycat = Device(), Device()
    enrol(client, mine)
    copycat.id = mine.id
    assert enrol(client, copycat, "ben-token").status_code == 503
    assert sign_in(client, mine).json == {"token": "login-asha"}


def test_turning_it_off_works_at_once_and_only_for_you(client):
    mine, bens = Device(), Device()
    enrol(client, mine)
    enrol(client, bens, "ben-token")
    assert call(client, "DELETE", "/api/passkeys").json == {"deleted": 1}
    assert sign_in(client, mine).status_code == 401
    assert sign_in(client, bens).status_code == 200


@pytest.mark.parametrize("body", [{}, [], None, "x", {"id": "../assessments/x"}, {"id": 5, "response": 1},
                                  {"id": "aaaa", "response": {"clientDataJSON": "%%%"}}])
def test_nonsense_is_refused_politely(client, body):
    assert client.post("/login/passkey", json=body).status_code in (400, 401)
    assert call(client, "POST", "/api/passkeys", body).status_code == 400


def test_a_deleted_or_blocked_login_cannot_come_back(monkeypatch, client):
    device = Device()
    enrol(client, device)

    def gone(uid):
        raise auth.NotSignedIn

    monkeypatch.setattr(auth, "login_token", gone)
    assert sign_in(client, device).status_code == 401


@pytest.mark.parametrize("found", ["gone", "blocked", "fine"])
def test_firebase_is_asked_whether_the_login_still_exists(monkeypatch, found):
    def look_up(uid, firebase):
        if found == "gone":
            raise auth.firebase_auth.UserNotFoundError("no such user")
        return SimpleNamespace(disabled=found == "blocked")

    monkeypatch.setattr(auth, "firebase_app", lambda: None)
    monkeypatch.setattr(auth.firebase_auth, "get_user", look_up)
    monkeypatch.setattr(auth.firebase_auth, "create_custom_token", lambda uid, app: f"pass-for-{uid}".encode())
    if found == "fine":
        assert REAL_LOGIN_TOKEN("asha") == "pass-for-asha"
    else:
        with pytest.raises(auth.NotSignedIn):
            REAL_LOGIN_TOKEN("asha")


def test_guessing_is_slowed_down(client):
    codes = [client.post("/login/passkey", json={}).status_code for _ in range(21)]
    assert codes[-1] == 429 and 429 not in codes[:20]


def test_waiting_codes_cannot_fill_the_memory():
    for _ in range(passkeys.MOST_WAITING + 50):
        passkeys.new_challenge()
    assert len(passkeys.waiting) <= passkeys.MOST_WAITING


# --- the privacy page ---

@pytest.mark.parametrize("provider, address, words", [
    ("template", "", "No AI service receives your answers"), ("", "https://ai.example/v1", "No AI service receives your answers"),
    ("ollama", "", "on the same computer as this app"), ("ollama", "http://big-pc.example:11434/v1", "an outside AI company (big-pc.example)"),
    ("hosted", "https://ai.example/v1", "an outside AI company (ai.example)"), ("hosted", "", "an outside AI company")])
def test_the_privacy_page_says_who_really_gets_the_answers(client, monkeypatch, provider, address, words):
    monkeypatch.setenv("LLM_PROVIDER", provider)
    monkeypatch.setenv("LLM_BASE_URL", address)
    page = " ".join(client.get("/privacy").text.split())
    assert words in page
    assert sum(w in page for w in ("No AI service receives your answers", "on the same computer as this app", "an outside AI company")) == 1


def test_the_app_sets_no_cookies_as_the_privacy_page_says(client):
    assert "sets no cookies" in client.get("/privacy").text
    for path in ("/", "/login", "/apply", "/account", "/privacy"):
        assert "Set-Cookie" not in client.get(path).headers
    assert "Set-Cookie" not in call(client, "POST", "/api/assess", TYPICAL).headers


def test_people_can_find_the_privacy_page_before_they_type_anything(client):
    for path in ("/", "/login", "/apply"):
        assert 'href="/privacy"' in client.get(path).text


def test_the_tests_cannot_reach_the_real_database():
    assert not os.environ["FIREBASE_SERVICE_ACCOUNT_PATH"]
    store.client.cache_clear()
    with pytest.raises(store.Unavailable):
        store.client()
