import numpy as np
import pandas as pd
import pytest
from sklearn.metrics import roc_auc_score

from features import APP_FIELDS, FULL_FIELDS, derive, field_of
from train import auc_with_covariance, cheapest_threshold, evaluate, fit_platt, pick_winner, split_by_date


def test_loan_to_income_is_added():
    out = derive(pd.DataFrame({"loan_amount": [5000], "annual_income": [20000.0], "years_in_job": [3.0]}))
    assert out.loc[0, "loan_to_income"] == 0.25


def test_zero_income_gives_a_missing_ratio_not_infinity():
    out = derive(pd.DataFrame({"loan_amount": [5000], "annual_income": [0.0], "years_in_job": [3.0]}))
    assert pd.isna(out.loc[0, "loan_to_income"])


def test_job_length_is_capped_like_the_training_data():
    out = derive(pd.DataFrame({"loan_amount": [1], "annual_income": [1.0], "years_in_job": [25.0]}))
    assert out.loc[0, "years_in_job"] == 10


def test_app_model_does_not_use_location():
    assert {"state", "zip3"} <= set(FULL_FIELDS)
    assert not {"state", "zip3"} & set(APP_FIELDS)


@pytest.mark.parametrize("column, field", [
    ("credit_score", "credit_score"), ("purpose_credit_card", "purpose"), ("home_ownership_RENT", "home_ownership"),
    ("missingindicator_years_in_job", "years_in_job"), ("loan_to_income", "loan_to_income"),
])
def test_model_columns_map_back_to_form_fields(column, field):
    assert field_of(column) == field


def test_split_trains_on_the_past_and_tests_on_the_future():
    months = pd.date_range("2013-01-01", "2013-12-01", freq="MS")
    train, valid, test = split_by_date(pd.DataFrame({"issued": months}))
    assert train["issued"].max() < valid["issued"].min() <= valid["issued"].max() < test["issued"].min()
    assert len(train) + len(valid) + len(test) == 12


def test_threshold_minimises_the_stated_cost():
    defaulted = np.array([0, 0, 1, 0, 1])
    risk = np.array([0.1, 0.2, 0.3, 0.4, 0.9])
    # A missed default costs 10: declining the good 0.4 borrower is worth it to catch the 0.3 default.
    assert 0.2 < cheapest_threshold(defaulted, risk, 10) <= 0.3
    # A missed default costs half a good customer: only the 0.9 borrower is worth declining.
    assert 0.4 < cheapest_threshold(defaulted, risk, 0.5) <= 0.9


def test_platt_recovers_known_calibration():
    rng = np.random.default_rng(0)
    scores = rng.normal(size=200_000)
    defaulted = rng.random(200_000) < 1 / (1 + np.exp(-(0.5 * scores - 1)))
    assert fit_platt(scores, defaulted) == pytest.approx((0.5, -1), abs=0.03)


def test_metrics_treat_default_as_the_positive_class():
    out = evaluate(np.array([1, 1, 0, 0, 0]), np.array([0.9, 0.2, 0.8, 0.1, 0.1]), threshold=0.5)
    assert out["confusion_matrix"] == {"good_approved": 2, "good_declined": 1, "default_approved": 1, "default_declined": 1}
    assert (out["precision"], out["recall"]) == (0.5, 0.5)
    assert out["approval_rate"] == 0.6


def test_auc_error_matches_sklearn_and_the_bootstrap():
    rng = np.random.default_rng(1)
    defaulted = rng.random(3000) < 0.2
    scores = rng.normal(size=3000) + 0.5 * defaulted
    auc, covariance = auc_with_covariance(defaulted, [scores])
    assert auc[0] == pytest.approx(roc_auc_score(defaulted, scores))
    draws = [rng.integers(0, 3000, 3000) for _ in range(400)]
    assert covariance[0, 0] ** 0.5 == pytest.approx(np.std([roc_auc_score(defaulted[i], scores[i]) for i in draws]), rel=0.15)


def test_a_tie_goes_to_the_simpler_model_but_a_clear_win_does_not():
    rng = np.random.default_rng(2)
    defaulted = rng.random(20_000) < 0.2
    good = rng.normal(size=20_000) + defaulted
    same = good + rng.normal(scale=0.01, size=20_000)
    weak = rng.normal(size=20_000) + 0.2 * defaulted
    assert pick_winner(defaulted, {"logistic_regression": weak, "xgboost": good, "neural_network": same}) == "xgboost"
    assert pick_winner(defaulted, {"logistic_regression": weak, "xgboost": weak, "neural_network": good}) == "neural_network"


def test_threshold_can_approve_everyone_when_that_is_cheapest():
    risk = np.full(10, 0.1)
    threshold = cheapest_threshold(np.array([1] + [0] * 9), risk, cost_ratio=5)
    assert (risk < threshold).all()
