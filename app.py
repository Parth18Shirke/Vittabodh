"""The VittaBodha web app.

Pages are empty shells anyone may load. Everything private is under /api/ and needs a Firebase token with a confirmed
email, which is checked here for every such request, so a new route cannot forget it. Run with: python app.py
"""
import itertools
import json
import logging
import math
import os
import time
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from firebase_admin.exceptions import FirebaseError
from flask import Flask, Response, abort, g, render_template, request
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from werkzeug.exceptions import HTTPException

import auth
import explain
import passkeys
import report
import scoring
import store
from form import FIELDS, PHRASES, validate

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

HERE = Path(__file__).parent
METRICS = json.loads((HERE / "results" / "metrics.json").read_text())
FAIRNESS = json.loads((HERE / "results" / "fairness.json").read_text())
EXAMPLE = {  # a made-up person, shown on the home page and at the start of the form. The score beside it is the model's real answer.
    "loan_amount": 12000, "purpose": "debt_consolidation", "annual_income": 60000, "debt_to_income": 17,
    "credit_score": 720, "years_in_job": 5, "home_ownership": "RENT",
}
SWITCHES = {"loan_amount": 28000, "annual_income": 110000, "credit_score": 660}  # answers a visitor can change on the home page
RECENT = 600  # seconds. Deleting the account or adding a key needs a sign-in this fresh, in case a computer was left open.
MESSAGES = {
    400: "We could not read that request. Please reload the page and try again.",
    401: "Please sign in again.",
    403: "This page is only for admins.",
    404: "We could not find that page.",
    405: "We could not find that page.",
    413: "That request is too large.",
    415: "We could not read that request. Please reload the page and try again.",
    429: "That was a lot of requests in a short time. Please wait a minute and try again.",
    500: "Something went wrong on our side. Please try again.",
    503: "This part is not available right now. Please try again later.",
}

app = Flask(__name__)
app.json.sort_keys = False  # keep the pillars and reasons in the order the model code gives them
app.jinja_env.policies["json.dumps_kwargs"] = {}
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024


class InvalidAnswers(Exception):
    pass


@app.before_request
def require_login():
    if not request.path.startswith("/api/"):
        return
    kind, _, token = request.headers.get("Authorization", "").partition(" ")
    if kind != "Bearer" or not token.strip():
        raise auth.NotSignedIn
    g.user = auth.verify(token.strip())
    if g.user.get("email_verified") is not True:
        return problem(403, "Please confirm your email address first.", reason="check_email")
    if request.path.startswith("/api/admin/") and not auth.is_admin(g.user):
        abort(403)


# Created after require_login, so limits are counted per signed-in person.
limiter = Limiter(
    lambda: g.user["uid"] if "user" in g else get_remote_address(), app=app, storage_uri="memory://",
    default_limits=["60 per minute"], default_limits_exempt_when=lambda: not request.path.startswith("/api/"),
)


# --- pages ---

@app.context_processor
def shared():
    env = lambda name: os.environ.get(f"FIREBASE_{name}", "")
    # Firebase's web config is public by design. It names the project and gives no access.
    return {"firebase": {"apiKey": env("API_KEY"), "authDomain": env("AUTH_DOMAIN"), "projectId": env("PROJECT_ID"), "appId": env("APP_ID")}}


@lru_cache
def examples():
    """The example and every mix of its switches, scored once. The home page needs no sign-in, so it cannot ask for a score."""
    mixes = itertools.product(*[(EXAMPLE[name], other) for name, other in SWITCHES.items()])
    applications = [EXAMPLE | dict(zip(SWITCHES, mix)) for mix in mixes]
    return [{"application": a, "result": scoring.score(a)} for a in applications]


@app.get("/")
def home():
    return render_template("home.html", examples=examples(), phrases=PHRASES, metrics=METRICS, fairness=FAIRNESS)


@app.get("/login")
def login():
    return render_template("login.html")


@app.get("/apply")
def apply():
    return render_template("apply.html", fields=FIELDS, example=examples()[0], phrases=PHRASES)


@app.get("/history")
def history():
    return render_template("history.html", phrases=PHRASES)


@app.get("/admin")
def admin():
    return render_template("admin.html")


@app.get("/account")
def account():
    return render_template("account.html")


@app.get("/privacy")
def privacy():
    return render_template("privacy.html", receiver=explain.receiver())


# --- signing in with a fingerprint: open to everyone, because nobody is signed in yet ---

@app.post("/login/passkey/options")
@limiter.limit("20 per minute")
def passkey_sign_in_options():
    return passkeys.sign_in_options()


@app.post("/login/passkey")
@limiter.limit("20 per minute")
def passkey_sign_in():
    try:
        return {"token": auth.login_token(passkeys.sign_in(request.get_json(silent=True)))}
    except (passkeys.Refused, auth.NotSignedIn) as error:
        app.logger.info("Fingerprint sign-in refused: %s", error)
        return problem(401, "That fingerprint sign-in is not set up here, or it was turned off. Please sign in another way.")


# --- private data ---

def read_application():
    answers = request.get_json()
    if not isinstance(answers, dict):
        abort(400)
    application, errors = validate(answers)
    if errors:
        raise InvalidAnswers(errors)
    return application


def only_looking():
    return request.args.get("save") == "0"


@app.post("/api/assess")
@limiter.limit("300 per minute")  # the page asks again while a slider moves, and one answer takes about 25 ms
@limiter.limit("60 per minute", exempt_when=only_looking)
def assess():
    application = read_application()
    result = scoring.score(application)
    saved = False
    if not only_looking():
        try:
            store.save(g.user["uid"], application, result)
            saved = True
        except store.Unavailable as error:  # the person still gets their answer
            app.logger.warning("Assessment not saved: %s", error)
    return {"result": result, "saved": saved}


@app.post("/api/explanation")
@limiter.limit("30 per minute")
def explanation():
    return explain.explain(scoring.score(read_application()))


@app.post("/api/report")
@limiter.limit("10 per minute")
def download_report():
    application = read_application()
    file = report.pdf(application, scoring.score(application))
    return Response(file, mimetype="application/pdf", headers={"Content-Disposition": "attachment; filename=vittabodha-report.pdf"})


@app.get("/api/history")
def my_history():
    rows = store.history(g.user["uid"])
    shown = ("application", "risk", "decision", "elrs")
    return {"assessments": [{"created": row["created"].isoformat(), **{k: row[k] for k in shown}} for row in rows]}


@app.delete("/api/history")
def delete_history():
    return {"deleted": store.delete_all("assessments", g.user["uid"])}


def signed_in_recently():
    return time.time() - g.user.get("auth_time", 0) <= RECENT


@app.get("/api/account")
def my_account():
    return {"passkeys": len(store.passkeys(g.user["uid"]))}


@app.delete("/api/account")
def delete_account():
    """The login goes last. If anything before it fails, the person can still sign in and try again."""
    if not signed_in_recently():
        return problem(403, "To protect your account, please sign in again before you delete it.", reason="sign_in_again")
    uid = g.user["uid"]
    store.delete_all("passkeys", uid)
    store.delete_all("assessments", uid)
    auth.delete_user(uid)
    return {"deleted": True}


@app.post("/api/passkeys/options")
def passkey_options():
    if not signed_in_recently():
        return problem(403, "To protect your account, please sign in again before you turn this on.", reason="sign_in_again")
    return passkeys.enrol_options(g.user["uid"], g.user.get("email") or "Your account")


@app.post("/api/passkeys")
def add_passkey():
    passkeys.enrol(g.user["uid"], request.get_json(silent=True))
    return {"saved": True}


@app.delete("/api/passkeys")
def delete_passkeys():
    return {"deleted": store.delete_all("passkeys", g.user["uid"])}


@app.get("/api/admin/stats")
def admin_stats():
    """Totals only. No answers, ids or emails leave the server."""
    rows = store.latest()
    average = lambda values: sum(values) / len(rows) if rows else None
    histogram = [0] * 10
    for row in rows:
        histogram[max(math.ceil(row["elrs"] / 10) - 1, 0)] += 1  # 50 is a decline, so it belongs with 40 to 50
    tested = METRICS["test"]["APP"][METRICS["app_winner"]]
    return {
        "live": {
            "assessments": len(rows),
            "people": len({row["uid"] for row in rows}),
            "approval_rate": average([row["decision"] == "approve" for row in rows]),
            "average_risk": average([row["risk"] for row in rows]),
            "elrs_histogram": histogram,
        },
        "model": {
            "name": METRICS["app_winner"], "threshold": scoring.load()["threshold"], "default_rate": METRICS["split"]["test"]["default_rate"],
            **{k: tested[k] for k in ("roc_auc", "approval_rate", "default_rate_if_approved")},
        },
    }


# --- errors: friendly words for the person, details only in the log ---

def wants_data():
    return request.path.startswith(("/api/", "/login/"))  # the rest are pages for people


def problem(code, message=None, **more):
    message = message or MESSAGES.get(code, MESSAGES[500 if code >= 500 else 400])
    if wants_data():
        return {"error": message, **more}, code
    return render_template("error.html", message=message), code


@app.errorhandler(InvalidAnswers)
def invalid_answers(error):
    return problem(400, "Please check the marked answers.", fields=error.args[0])


@app.errorhandler(auth.NotSignedIn)
def not_signed_in(error):
    return problem(401)


@app.errorhandler(passkeys.Refused)
def passkey_refused(error):
    app.logger.info("Fingerprint set-up refused: %s", error)
    return problem(400, "Fingerprint sign-in could not be turned on. Please try again.")


@app.errorhandler(store.Unavailable)
@app.errorhandler(FirebaseError)
def unavailable(error):
    app.logger.error("Service unavailable: %s", error)
    return problem(503)


@app.errorhandler(HTTPException)
def http_error(error):
    return problem(error.code)


@app.errorhandler(Exception)
def crash(error):
    app.logger.exception("Unexpected error")
    return problem(500)


@app.after_request
def safe_headers(response):
    policy = {
        "default-src": "'self'",
        "script-src": "'self' https://www.gstatic.com/firebasejs/ https://apis.google.com",
        "img-src": "'self' data:",
        "connect-src": "'self' https://identitytoolkit.googleapis.com https://securetoken.googleapis.com",
        "frame-src": f"https://{os.environ.get('FIREBASE_AUTH_DOMAIN') or 'invalid.invalid'}",
        "object-src": "'none'", "base-uri": "'none'", "form-action": "'self'", "frame-ancestors": "'none'",
    }
    response.headers["Content-Security-Policy"] = "; ".join(f"{k} {v}" for k, v in policy.items())
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    if wants_data():
        response.headers["Cache-Control"] = "no-store"
    return response


if __name__ == "__main__":
    from waitress import serve

    port = int(os.environ.get("PORT", 5000))
    print(f"VittaBodha is running at http://localhost:{port}")
    serve(app, host="127.0.0.1", port=port, threads=8)
