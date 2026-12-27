import itertools

import joblib
import numpy as np
import pandas as pd
import pytest

import scoring

TYPICAL = {
    "loan_amount": 12000, "purpose": "debt_consolidation", "annual_income": 60000, "debt_to_income": 17,
    "credit_score": 695, "years_in_job": 5, "home_ownership": "RENT",
}


def many_applications():
    options = itertools.product([1000, 12000, 35000], [20000, 60000, 250000], [2, 18, 34], [662, 700, 820], [None, 0, 10],
                                ["RENT", "MORTGAGE"], ["car", "small_business"])
    names = ["loan_amount", "annual_income", "debt_to_income", "credit_score", "years_in_job", "home_ownership", "purpose"]
    return [dict(zip(names, values)) for values in list(options)[::7]]


@pytest.fixture(scope="module")
def scored():
    return [(a, scoring.score(a)) for a in many_applications()]


def test_risk_matches_the_saved_training_pipeline():
    saved = joblib.load("models/app_model.joblib")
    margin = saved["model"].predict(saved["prepare"].transform(pd.DataFrame([TYPICAL])), output_margin=True)[0]
    expected = 1 / (1 + np.exp(-(saved["platt"][0] * margin + saved["platt"][1])))
    assert scoring.score(TYPICAL)["risk"] == pytest.approx(expected, abs=1e-6)


def test_elrs_and_decision_never_contradict(scored):
    decisions = {result["decision"] for _, result in scored}
    assert decisions == {"approve", "decline"}
    for _, result in scored:
        assert (result["elrs"]["total"] > 50) == (result["decision"] == "approve")
        assert (result["risk"] < result["threshold"]) == (result["decision"] == "approve")


def test_even_a_hair_above_the_cutoff_is_not_shown_as_a_contradiction():
    threshold = 0.16
    assert scoring.elrs_total(threshold, threshold) <= 50
    assert scoring.elrs_total(threshold - 1e-9, threshold) > 50


def test_doubling_the_odds_costs_fifteen_points():
    odds = lambda p: p / (1 + p)
    assert scoring.elrs_total(odds(0.1), 0.16) - scoring.elrs_total(odds(0.2), 0.16) == pytest.approx(15, abs=0.2)


def test_starting_points_plus_pillars_equal_the_total(scored):
    checked = 0
    for _, result in scored:
        elrs = result["elrs"]
        if 0 < elrs["total"] < 100:
            assert elrs["start"] + sum(elrs["pillars"].values()) == pytest.approx(elrs["total"], abs=0.5)
            checked += 1
    assert checked > 50


def test_all_five_pillars_are_reported():
    assert list(scoring.score(TYPICAL)["elrs"]["pillars"]) == [
        "Credit Health", "Income & Stability", "Asset & Collateral", "Debt Burden", "Profile Risk"]


@pytest.mark.parametrize("field, better", [("credit_score", 760), ("annual_income", 90000), ("debt_to_income", 5), ("loan_amount", 5000)])
def test_improving_a_field_never_lowers_the_score(field, better):
    assert scoring.score(TYPICAL | {field: better})["elrs"]["total"] >= scoring.score(TYPICAL)["elrs"]["total"]


def job_points(application):
    result = scoring.score(application)
    return next((r["points"] for r in result["reasons_for"] + result["reasons_against"] if r["field"] == "years_in_job"), 0)


def test_more_years_in_the_job_never_raise_the_risk():
    for application in many_applications()[::4]:
        risks = [scoring.score(application | {"years_in_job": years})["risk"] for years in range(12)]
        assert all(later <= earlier + 1e-6 for earlier, later in zip(risks, risks[1:]))  # adding up the points rounds at about 1e-8


def test_ten_years_in_the_job_is_never_shown_as_a_reason_against():
    assert min(job_points(a | {"years_in_job": 10}) for a in many_applications()[::2]) >= 0


def test_reasons_are_split_by_direction(scored):
    for _, result in scored:
        assert all(r["points"] > 0 for r in result["reasons_for"])
        assert all(r["points"] < 0 for r in result["reasons_against"])


def test_values_outside_the_training_data_are_flagged():
    assert scoring.score(TYPICAL)["warnings"] == []
    assert "credit score" in scoring.score(TYPICAL | {"credit_score": 450})["warnings"][0].lower()
