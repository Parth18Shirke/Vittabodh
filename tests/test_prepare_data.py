import hashlib

import pandas as pd
import pytest

from prepare_data import checksum_ok, clean_cards, clean_loans


def loan(**columns):
    row = {
        "id": 1, "issue_d": "Dec-2013", "revenue": 60000.0, "dti_n": 15.0, "loan_amnt": 10000, "fico_n": 700.0,
        "experience_c": 1, "emp_length": "3 years", "purpose": "car", "home_ownership_n": "RENT", "addr_state": "CA",
        "zip_code": "941xx", "Default": 1, "title": "My car", "desc": "Call me on 555-0100",
    }
    return pd.DataFrame([row | columns])


def card(**columns):
    row = {"ID": 1, "X1": 20000, "X2": 2, "X3": 2, "X4": 1, "X5": 24, "Y": 1} | {f"X{i}": 0 for i in range(6, 24)}
    return pd.DataFrame([row | columns])


@pytest.mark.parametrize("text, years", [("< 1 year", 0), ("1 year", 1), ("7 years", 7), ("10+ years", 10)])
def test_job_length_becomes_a_number(text, years):
    assert clean_loans(loan(emp_length=text)).iloc[0]["years_in_job"] == years


def test_unknown_job_length_becomes_missing():
    assert pd.isna(clean_loans(loan(emp_length="NI")).iloc[0]["years_in_job"])


@pytest.mark.parametrize("placeholder", [999.0, -1.0])
def test_impossible_debt_ratio_becomes_missing(placeholder):
    assert pd.isna(clean_loans(loan(dti_n=placeholder)).iloc[0]["debt_to_income"])


def test_text_typed_by_borrowers_is_dropped():
    assert "555-0100" not in clean_loans(loan()).to_csv()


def test_loans_too_recent_to_have_finished_are_dropped():
    loans = pd.concat([loan(issue_d="Dec-2013"), loan(issue_d="Jan-2014"), loan(issue_d="Jun-2018")])
    assert clean_loans(loans)["issued"].dt.strftime("%Y-%m").tolist() == ["2013-12"]


def test_outcome_and_amounts_are_kept_as_they_are():
    row = clean_loans(loan()).iloc[0]
    assert (row["defaulted"], row["loan_amount"], row["annual_income"], row["credit_score"]) == (1, 10000, 60000, 700)


@pytest.mark.parametrize("code, label", [(1, "male"), (2, "female")])
def test_card_gender_codes_get_labels(code, label):
    assert clean_cards(card(X2=code)).iloc[0]["gender"] == label


@pytest.mark.parametrize("column, code, name", [("X3", 0, "education"), ("X3", 6, "education"), ("X4", 0, "marital_status")])
def test_undocumented_card_codes_become_other(column, code, name):
    assert clean_cards(card(**{column: code})).iloc[0][name] == "other"


def test_card_months_are_named_newest_first():
    row = clean_cards(card(X6=2, X12=500, X18=70)).iloc[0]
    assert (row["repay_status_1"], row["bill_1"], row["paid_1"]) == (2, 500, 70)


def test_changed_download_is_rejected(tmp_path):
    file = tmp_path / "x.csv"
    file.write_bytes(b"data")
    assert checksum_ok(file, hashlib.md5(b"data").hexdigest())
    assert not checksum_ok(file, hashlib.md5(b"other").hexdigest())
