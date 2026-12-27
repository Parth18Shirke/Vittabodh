import pandas as pd
import pytest

from fairness import age_band, group_report


def people():
    # Ten men: 4 defaults, all declined. 6 good, 2 of them declined. Ten women: 2 defaults, 1 declined, no good ones declined.
    men = [(1, 0.9)] * 4 + [(0, 0.8)] * 2 + [(0, 0.1)] * 4
    women = [(1, 0.9)] + [(1, 0.1)] + [(0, 0.2)] * 8
    rows = [("male", *r) for r in men] + [("female", *r) for r in women]
    return pd.DataFrame(rows, columns=["gender", "defaulted", "risk"])


def test_rates_are_worked_out_inside_each_group():
    report = group_report(people(), "gender", threshold=0.5)
    men, women = report["groups"]["male"], report["groups"]["female"]
    assert (men["people"], men["default_rate"], men["approval_rate"]) == (10, 0.4, 0.4)
    assert (women["default_rate"], women["approval_rate"]) == (0.2, 0.9)
    assert men["defaults_caught"] == 1.0 and women["defaults_caught"] == 0.5
    assert men["good_customers_declined"] == pytest.approx(0.3333, abs=1e-4) and women["good_customers_declined"] == 0


def test_approval_ratio_compares_the_worst_group_with_the_best():
    report = group_report(people(), "gender", threshold=0.5)
    assert report["approval_ratio"] == pytest.approx(0.4 / 0.9, abs=1e-4)
    assert report["passes_four_fifths_rule"] is False


def test_age_bands():
    assert age_band(pd.Series([21, 29, 30, 59, 60, 79])).tolist() == ["21-29", "21-29", "30-39", "50-59", "60+", "60+"]
