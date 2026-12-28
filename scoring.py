"""Turn one application into a risk, a decision and an explained score.

ELRS (Explainable Loan Risk Score) is a 0-100 view of the model's own calibrated risk:

    ELRS = 50 + 15 * log2(cut-off odds / applicant odds)        odds = risk / (1 - risk)

- 50 is exactly the decision cut-off, so the score and the decision cannot disagree.
- Every doubling of the odds of default costs 15 points. Higher is safer.
- TreeSHAP splits the model's log-odds into one part per column, and those parts add up exactly.
  Calibration (Platt) only stretches and shifts log-odds, so the parts still add up as ELRS points:
  start (an average borrower) + five pillars = ELRS, before it is limited to 0-100.
"""
import math
from functools import lru_cache
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import xgboost

from features import APP_FIELDS, field_of

MODEL = Path(__file__).parent / "models" / "app_model.joblib"
POINTS_PER_LOG_ODDS = 15 / math.log(2)

PILLARS = {
    "Credit Health": ["credit_score"],
    "Income & Stability": ["annual_income", "years_in_job"],
    "Asset & Collateral": ["home_ownership"],  # the loans are unsecured, so this is home ownership only
    "Debt Burden": ["debt_to_income", "loan_amount", "loan_to_income"],
    "Profile Risk": ["purpose"],
}
PILLAR_OF = {field: pillar for pillar, fields in PILLARS.items() for field in fields}
LABELS = {
    "credit_score": "Credit score (FICO)",
    "annual_income": "Yearly income",
    "years_in_job": "Time in current job",
    "home_ownership": "Home ownership",
    "debt_to_income": "Existing debt payments",
    "loan_amount": "Loan amount",
    "loan_to_income": "Loan size compared with income",
    "purpose": "Loan purpose",
}


@lru_cache
def load():
    return joblib.load(MODEL)


def log_odds(p):
    p = min(max(p, 1e-9), 1 - 1e-9)
    return math.log(p / (1 - p))


def elrs_total(risk, threshold):
    """Rounded away from the cut-off, so 50.0 can never appear beside an approval."""
    points = 50 + POINTS_PER_LOG_ODDS * (log_odds(threshold) - log_odds(risk))
    rounded = math.ceil(points * 10) / 10 if risk < threshold else math.floor(points * 10) / 10
    return min(max(rounded, 0.0), 100.0)


def shown_value(field, application):
    if field == "loan_to_income":
        return f"{application['loan_amount'] / application['annual_income']:.0%} of yearly income"
    value = application.get(field)
    if value is None:
        return "not given"
    if field in ("loan_amount", "annual_income"):
        return f"${value:,.0f}"
    if field == "debt_to_income":
        return f"{value:g}% of monthly income"
    if field == "years_in_job":
        return "10+ years" if value >= 10 else "under 1 year" if value < 1 else f"{value:g} years"
    return str(value).replace("_", " ").lower() if isinstance(value, str) else f"{value:g}"


def score(application):
    saved = load()
    (slope, intercept), threshold = saved["platt"], saved["threshold"]
    row = pd.DataFrame([application], columns=APP_FIELDS)
    numbers = list(saved["ranges"])
    row[numbers] = row[numbers].astype("float64")  # a blank answer becomes a missing value
    columns = saved["prepare"].transform(row)

    booster = saved["model"].get_booster()
    trees = (0, saved["model"].best_iteration + 1)
    *parts, base = booster.predict(xgboost.DMatrix(columns), pred_contribs=True, iteration_range=trees)[0].astype(float)
    risk = float(1 / (1 + np.exp(-(slope * (base + sum(parts)) + intercept))))

    points = dict.fromkeys(LABELS, 0.0)
    for column, part in zip(columns.columns, parts):
        points[field_of(column)] -= POINTS_PER_LOG_ODDS * slope * part
    start = 50 + POINTS_PER_LOG_ODDS * (log_odds(threshold) - (slope * base + intercept))

    reasons = [
        {"field": f, "pillar": PILLAR_OF[f], "label": LABELS[f], "value": shown_value(f, application), "points": round(p, 1)}
        for f, p in sorted(points.items(), key=lambda item: -abs(item[1])) if abs(p) >= 0.05
    ]
    return {
        "risk": risk,
        "threshold": threshold,
        "decision": "approve" if risk < threshold else "decline",
        "elrs": {
            "total": elrs_total(risk, threshold),
            "start": round(start, 1),
            "pillars": {name: round(sum(points[f] for f in fields), 1) for name, fields in PILLARS.items()},
        },
        "reasons_for": [r for r in reasons if r["points"] > 0],
        "reasons_against": [r for r in reasons if r["points"] < 0],
        "warnings": [
            f"The answer for \"{LABELS[f]}\" is outside the range the model learned from ({low:g} to {high:g}). Treat this result with extra care."
            for f, (low, high) in saved["ranges"].items()
            if application.get(f) is not None and not low <= application[f] <= high and f != "years_in_job"
        ],
    }
