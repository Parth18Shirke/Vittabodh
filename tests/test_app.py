"""The web app: who may call what, what is accepted, and that it says exactly what the model says."""
import io
import json
import math
import re
import time

import pytest
import requests
from firebase_admin.exceptions import FirebaseError

import app as web
import auth
import explain
import scoring
import store
from form import FIELDS, PHRASES, validate
from tests.fakes import FakeFirestore
from tests.test_scoring import TYPICAL

PRIVATE = [
    ("POST", "/api/assess"), ("POST", "/api/explanation"), ("POST", "/api/report"),
    ("GET", "/api/history"), ("DELETE", "/api/history"), ("GET", "/api/admin/stats"),
    ("GET", "/api/account"), ("DELETE", "/api/account"),
    ("POST", "/api/passkeys/options"), ("POST", "/api/passkeys"), ("DELETE", "/api/passkeys"),
]
PEOPLE = {
    "asha-token": {"uid": "asha", "email": "asha@example.com", "name": "Asha", "email_verified": True, "auth_time": time.time()},
    "ben-token": {"uid": "ben", "email_verified": True, "auth_time": time.time()},
    "admin-token": {"uid": "boss", "admin": True, "email_verified": True},
}


@pytest.fixture
def database(monkeypatch):
    fake = FakeFirestore()
    monkeypatch.setattr(store, "client", lambda: fake)
    return fake


@pytest.fixture
def client(monkeypatch, database):
    def check(token):
        if token not in PEOPLE:
            raise auth.NotSignedIn
        return PEOPLE[token]

    monkeypatch.setattr(auth, "verify", check)
    monkeypatch.setenv("LLM_PROVIDER", "template")
    web.limiter.reset()
    return web.app.test_client()


def call(client, method, path, body=None, token="asha-token"):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return client.open(path, method=method, json=body, headers=headers)


# --- who may call what ---

@pytest.mark.parametrize("method, path", PRIVATE)
@pytest.mark.parametrize("header", [None, "", "Bearer", "Bearer ", "Bearer stolen", "Basic asha-token", "asha-token"])
def test_every_private_route_needs_a_valid_token(client, method, path, header):
    reply = client.open(path, method=method, json=TYPICAL, headers={"Authorization": header} if header is not None else {})
    assert reply.status_code == 401
    assert set(reply.json) == {"error"}


def test_no_api_route_is_missing_from_the_login_test():
    routes = {(m, r.rule) for r in web.app.url_map.iter_rules() if r.rule.startswith("/api/") for m in r.methods - {"HEAD", "OPTIONS"}}
    assert routes == set(PRIVATE)


def test_an_unknown_api_path_does_not_answer_strangers(client):
    assert client.get("/api/nothing-here").status_code == 401


def test_admin_page_data_is_refused_to_normal_users(client):
    assert call(client, "GET", "/api/admin/stats").status_code == 403
    assert call(client, "GET", "/api/admin/stats", token="admin-token").status_code == 200


@pytest.mark.parametrize("claim", ["true", 1, "yes", None, {}])
def test_only_a_real_true_makes_an_admin(client, monkeypatch, claim):
    monkeypatch.setitem(PEOPLE, "odd-token", {"uid": "odd", "admin": claim, "email_verified": True})
    assert call(client, "GET", "/api/admin/stats", token="odd-token").status_code == 403


def test_the_real_token_check_refuses_a_made_up_token(monkeypatch):
    monkeypatch.setenv("FIREBASE_PROJECT_ID", "demo-project")
    monkeypatch.delenv("FIREBASE_SERVICE_ACCOUNT_PATH", raising=False)
    for token in ("junk", "a.b.c", "x" * 5000):
        with pytest.raises(auth.NotSignedIn):
            auth.verify(token)


def test_a_sign_in_outage_is_not_blamed_on_the_user(client, monkeypatch):
    def outage(token):
        raise FirebaseError("UNAVAILABLE", "could not fetch https://google/keys")

    monkeypatch.setattr(auth, "verify", outage)
    reply = call(client, "GET", "/api/history")
    assert reply.status_code == 503
    assert "google/keys" not in reply.text


# --- the answer itself ---

def test_a_valid_application_gets_exactly_what_the_model_says(client):
    reply = call(client, "POST", "/api/assess", TYPICAL)
    assert reply.status_code == 200
    expected = json.loads(json.dumps(scoring.score(TYPICAL)))
    assert reply.json["result"] == expected


def test_numbers_sent_as_text_by_a_form_give_the_same_answer(client):
    as_text = {k: str(v) for k, v in TYPICAL.items()}
    assert call(client, "POST", "/api/assess", as_text).json["result"] == call(client, "POST", "/api/assess", TYPICAL).json["result"]


@pytest.mark.parametrize("blank", ["", None])
def test_job_length_may_be_left_blank(client, blank):
    reply = call(client, "POST", "/api/assess", {**TYPICAL, "years_in_job": blank})
    assert reply.status_code == 200
    assert reply.json["result"]["risk"] == scoring.score({**TYPICAL, "years_in_job": None})["risk"]


@pytest.mark.parametrize("field, value", [
    ("loan_amount", ""), ("loan_amount", None), ("loan_amount", "abc"), ("loan_amount", -5), ("loan_amount", 0),
    ("loan_amount", 1e12), ("loan_amount", 10**400), ("loan_amount", "nan"), ("loan_amount", "inf"), ("loan_amount", True), ("loan_amount", [1]),
    ("annual_income", 0), ("annual_income", {"$gt": 0}), ("debt_to_income", -1), ("debt_to_income", 101),
    ("credit_score", 299), ("credit_score", 851), ("years_in_job", -1), ("years_in_job", 200),
    ("purpose", "yacht"), ("purpose", ""), ("purpose", 3), ("home_ownership", "rent; drop table"), ("home_ownership", None),
])
def test_a_bad_value_is_refused_and_the_field_is_named(client, database, field, value):
    reply = call(client, "POST", "/api/assess", {**TYPICAL, field: value})
    assert reply.status_code == 400
    assert list(reply.json["fields"]) == [field]
    assert database.rows == []


def test_all_missing_answers_are_reported_together(client):
    reply = call(client, "POST", "/api/assess", {})
    assert set(reply.json["fields"]) == set(TYPICAL) - {"years_in_job"}


@pytest.mark.parametrize("body", [b"", b"not json", b"[1, 2]", b'"text"', b"null"])
def test_a_body_that_is_not_an_object_is_a_friendly_400(client, body):
    reply = client.post("/api/assess", data=body, headers={"Authorization": "Bearer asha-token", "Content-Type": "application/json"})
    assert reply.status_code == 400
    assert "error" in reply.json


def test_huge_requests_are_refused(client):
    assert call(client, "POST", "/api/assess", {**TYPICAL, "note": "x" * 50_000}).status_code == 413


def test_details_of_a_crash_stay_in_the_log(client, monkeypatch, caplog):
    def crash(_):
        raise RuntimeError("secret path C:/keys")

    monkeypatch.setattr(scoring, "score", crash)
    reply = call(client, "POST", "/api/assess", TYPICAL)
    assert reply.status_code == 500
    assert "secret" not in reply.text
    assert "secret path" in caplog.text


# --- the explanation ---

def test_the_decision_does_not_wait_for_the_language_model(client, monkeypatch):
    monkeypatch.setattr(explain, "explain", lambda result: pytest.fail("the first request called the explanation"))
    assert "explanation" not in call(client, "POST", "/api/assess", TYPICAL).json


def test_the_explanation_survives_the_language_model_being_down(client, monkeypatch):
    def down(*args, **kwargs):
        raise requests.ConnectionError("refused")

    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    monkeypatch.setenv("LLM_MODEL", "some-model")
    monkeypatch.setattr(requests, "post", down)
    reply = call(client, "POST", "/api/explanation", TYPICAL)
    assert reply.status_code == 200
    assert reply.json == {"text": explain.template(scoring.score(TYPICAL)), "source": "template"}


def test_no_name_or_email_reaches_the_language_model(client, monkeypatch):
    sent = []

    def listen(url, **kwargs):
        sent.append(json.dumps(kwargs))
        raise requests.Timeout

    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    monkeypatch.setenv("LLM_MODEL", "some-model")
    monkeypatch.setattr(requests, "post", listen)
    call(client, "POST", "/api/explanation", TYPICAL)
    assert len(sent) == 1
    assert not any(private in sent[0].lower() for private in ("asha", "example.com", "asha-token"))


# --- history ---

def test_history_shows_only_your_own_assessments_newest_first(client):
    call(client, "POST", "/api/assess", TYPICAL)
    call(client, "POST", "/api/assess", {**TYPICAL, "loan_amount": 5000})
    call(client, "POST", "/api/assess", {**TYPICAL, "loan_amount": 9999}, token="ben-token")
    rows = call(client, "GET", "/api/history").json["assessments"]
    assert [r["application"]["loan_amount"] for r in rows] == [5000, 12000]
    assert rows[1]["risk"] == scoring.score(TYPICAL)["risk"]
    assert rows[1]["decision"] == scoring.score(TYPICAL)["decision"]
    assert rows[0]["created"] > rows[1]["created"]


def test_a_user_cannot_ask_for_someone_elses_history(client):
    call(client, "POST", "/api/assess", TYPICAL, token="ben-token")
    assert call(client, "GET", "/api/history?uid=ben").json["assessments"] == []
    assert call(client, "POST", "/api/assess", {**TYPICAL, "uid": "ben"}).status_code == 200
    assert len(call(client, "GET", "/api/history", token="ben-token").json["assessments"]) == 1


def test_names_and_emails_are_not_stored(client, database):
    call(client, "POST", "/api/assess", TYPICAL)
    assert len(database.rows) == 1
    saved = json.dumps(database.rows[0], default=str).lower()
    assert "example.com" not in saved and '"name"' not in saved


def test_a_rerun_from_history_is_not_saved_twice(client, database):
    reply = call(client, "POST", "/api/assess?save=0", TYPICAL)
    assert reply.status_code == 200 and reply.json["saved"] is False
    assert database.rows == []


def test_the_decision_still_comes_back_when_storage_is_down(client, monkeypatch):
    def down():
        raise store.Unavailable("no service account")

    monkeypatch.setattr(store, "client", down)
    reply = call(client, "POST", "/api/assess", TYPICAL)
    assert reply.status_code == 200
    assert reply.json["saved"] is False
    assert reply.json["result"]["decision"] in ("approve", "decline")
    for path, token in (("/api/history", "asha-token"), ("/api/admin/stats", "admin-token")):
        reply = call(client, "GET", path, token=token)
        assert reply.status_code == 503
        assert "service account" not in reply.json["error"]


def test_storage_without_a_service_account_says_it_is_unavailable(monkeypatch):
    monkeypatch.delenv("FIREBASE_SERVICE_ACCOUNT_PATH", raising=False)
    store.client.cache_clear()
    with pytest.raises(store.Unavailable):
        store.client()


# --- admin ---

def test_admin_totals_add_up_and_name_nobody(client):
    applications = [TYPICAL, {**TYPICAL, "credit_score": 820}, {**TYPICAL, "debt_to_income": 34, "loan_amount": 35000}]
    for body, token in zip(applications, ("asha-token", "ben-token", "ben-token")):
        call(client, "POST", "/api/assess", body, token=token)
    results = [scoring.score(a) for a in applications]
    reply = call(client, "GET", "/api/admin/stats", token="admin-token")
    live = reply.json["live"]
    assert live["assessments"] == 3 and live["people"] == 2
    assert live["approval_rate"] == pytest.approx(sum(r["decision"] == "approve" for r in results) / 3)
    assert live["average_risk"] == pytest.approx(sum(r["risk"] for r in results) / 3)
    assert sum(live["elrs_histogram"]) == 3
    assert not any(person in reply.text for person in ("asha", "ben", "example.com"))


def test_admin_page_with_no_data_shows_no_made_up_numbers(client):
    live = call(client, "GET", "/api/admin/stats", token="admin-token").json["live"]
    assert live["assessments"] == 0
    assert live["approval_rate"] is None and live["average_risk"] is None


def test_admin_model_numbers_come_from_the_results_file(client):
    model = call(client, "GET", "/api/admin/stats", token="admin-token").json["model"]
    saved = json.load(open("results/metrics.json"))["test"]["APP"]["xgboost"]
    assert model["roc_auc"] == saved["roc_auc"]
    assert model["approval_rate"] == saved["approval_rate"]


# --- pdf ---

def test_the_pdf_report_repeats_the_same_result(client):
    from pypdf import PdfReader

    reply = call(client, "POST", "/api/report", TYPICAL)
    assert reply.status_code == 200 and reply.mimetype == "application/pdf"
    text = " ".join(page.extract_text() for page in PdfReader(io.BytesIO(reply.data)).pages)
    result = scoring.score(TYPICAL)
    for expected in (f"{result['risk']:.1%}", str(result["elrs"]["total"]), "not credit advice", "Credit Health", "$12,000"):
        assert expected in text
    assert "asha" not in text.lower()


def test_the_pdf_report_checks_its_input(client):
    assert call(client, "POST", "/api/report", {**TYPICAL, "purpose": "<b>x</b>"}).status_code == 400


# --- limits, pages and headers ---

def test_one_person_cannot_flood_the_language_model(client):
    codes = [call(client, "POST", "/api/explanation", TYPICAL).status_code for _ in range(31)]
    assert codes == [200] * 30 + [429]
    assert call(client, "POST", "/api/explanation", TYPICAL, token="ben-token").status_code == 200


def test_moving_a_slider_is_not_blocked_but_saving_stays_limited(client, monkeypatch):
    monkeypatch.setattr(scoring, "score", lambda application, result=scoring.score(TYPICAL): result)
    live = [call(client, "POST", "/api/assess?save=0", TYPICAL).status_code for _ in range(100)]
    assert set(live) == {200}
    saved = [call(client, "POST", "/api/assess", TYPICAL).status_code for _ in range(61)]
    assert saved == [200] * 60 + [429]
    assert call(client, "POST", "/api/assess?save=0", TYPICAL).status_code == 200
    rest = [call(client, "POST", "/api/assess?save=0", TYPICAL).status_code for _ in range(300)]
    assert rest[-1] == 429


@pytest.mark.parametrize("path", ["/", "/login", "/apply", "/history", "/admin", "/account", "/privacy"])
def test_pages_load_with_safe_headers(client, path):
    reply = client.get(path)
    assert reply.status_code == 200
    policy = reply.headers["Content-Security-Policy"]
    assert "'unsafe-inline'" not in policy.split("script-src")[1].split(";")[0]
    assert "frame-ancestors 'none'" in policy
    assert reply.headers["X-Content-Type-Options"] == "nosniff"
    assert "not credit advice" in reply.text.lower()


def test_the_form_offers_exactly_what_the_model_knows(client):
    page = client.get("/apply").text
    for options in scoring.load()["categories"].values():
        for option in options:
            assert f'value="{option}"' in page


def test_home_page_numbers_come_from_the_results_files(client):
    page = client.get("/").text
    model = json.load(open("results/metrics.json"))["test"]["APP"]["xgboost"]
    assert f"{model['roc_auc']:.3f}" in page
    assert f"{model['approval_rate']:.1%}" in page


def test_no_server_secret_reaches_the_browser(client, monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "sk-private-value")
    monkeypatch.setenv("FIREBASE_SERVICE_ACCOUNT_PATH", "C:/keys/private-file.json")
    for path in ("/", "/login", "/apply", "/history", "/admin", "/account", "/privacy"):
        page = client.get(path).text
        assert "sk-private-value" not in page and "private-file" not in page


def test_a_missing_page_is_friendly(client):
    reply = client.get("/nope")
    assert reply.status_code == 404
    assert "VittaBodha" in reply.text


def page_data(page, name):
    return json.loads(page.split(f'<script id="{name}" type="application/json">')[1].split("</script>")[0])


def test_pages_keep_the_order_the_model_code_uses(client):
    first = page_data(client.get("/").text, "examples")[0]["result"]
    assert list(first["elrs"]["pillars"]) == list(scoring.PILLARS)
    assert list(call(client, "POST", "/api/assess", TYPICAL).json["result"]["elrs"]["pillars"]) == list(scoring.PILLARS)


def test_every_example_on_the_home_page_is_what_the_model_really_says(client):
    page = client.get("/").text
    examples = page_data(page, "examples")
    for example in examples:
        assert validate(example["application"]) == (example["application"], {})
        assert example["result"] == scoring.score(example["application"])
    assert {e["result"]["decision"] for e in examples} == {"approve", "decline"}
    # each answer a visitor can switch must lead to an example that exists
    known = [e["application"] for e in examples]
    choices = {name: {a[name] for a in known} for name in known[0]}
    assert len(known) == math.prod(len(values) for values in choices.values())


def test_the_form_starts_with_a_loan_the_server_accepts(client):
    page = client.get("/apply").text
    example = page_data(page, "example")
    assert validate(example["application"])[1] == {}
    assert example["result"] == scoring.score(example["application"])
    assert "example" in page.lower()


def test_sliders_stay_inside_what_the_server_accepts(client):
    page = client.get("/apply").text
    for field in FIELDS:
        if "options" in field:
            continue
        low, high, step = field["slider"]
        assert field["min"] <= low < high <= field["max"] and step > 0
        assert f'min="{low}" max="{high}" step="{step}"' in page


def test_every_option_can_be_said_in_the_sentence():
    assert {name: list(words) for name, words in PHRASES.items()} == {f["name"]: list(f["options"]) for f in FIELDS if "options" in f}


def test_the_theme_is_set_before_the_page_is_drawn(client):
    """A deferred script would flash the light page at people who chose the dark one."""
    head = client.get("/").text.split("</head>")[0]
    assert '<script src="/static/js/theme.js"></script>' in head
    assert "light or dark" in client.get("/privacy").text


@pytest.mark.parametrize("path", ["/", "/login", "/apply", "/history", "/admin", "/account", "/privacy"])
def test_headings_and_table_headers_work_for_screen_readers(client, path):
    page = client.get(path).text
    levels = [int(n) for n in re.findall(r"<h([1-6])", page)]
    assert levels[0] == 1 and all(after - before <= 1 for before, after in zip(levels, levels[1:]))
    assert not re.search(r"<th[^>]*>\s*</th>", page)


def test_the_form_says_that_a_blank_job_length_costs_points(client):
    blank = scoring.score(TYPICAL | {"years_in_job": None})
    assert blank["elrs"]["total"] < scoring.score(TYPICAL | {"years_in_job": 0})["elrs"]["total"]
    assert "A blank answer lowers the score" in client.get("/apply").text
