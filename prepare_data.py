"""Download the two open datasets, clean them and save one tidy table for each.

Run:    .venv\\Scripts\\python prepare_data.py
Writes: data/loans.parquet, data/cards.parquet and results/data_summary.json

Lending Club loans (the app's model), CC BY 4.0:
    Ariza-Garzon, Sanz-Guerrero, Arroyo Gallardo, Lending Club (2024). doi:10.5281/zenodo.11295916
UCI Default of Credit Card Clients (the fairness study), CC BY 4.0:
    Yeh (2009). doi:10.24432/C55S3H
"""
import hashlib
import json
import sys
import urllib.request
from pathlib import Path

import pandas as pd

RAW = Path("data/raw")
LOANS = Path("data/loans.parquet")
CARDS = Path("data/cards.parquet")
SUMMARY = Path("results/data_summary.json")

DOWNLOADS = {
    "lending_club.csv": (
        "https://zenodo.org/api/records/11295916/files/LC_loans_granting_model_dataset.csv/content",
        "b019384d6bc65bf2a3e839362e4ff502",
    ),
    "uci_cards.csv": ("https://archive.ics.uci.edu/static/public/350/data.csv", "802fbe6025a33cdbb3e3a9b07598956f"),
}

# The publishers left out loans that were still running at the end of 2018. A recent loan is
# therefore only present if it ended early, which distorts default rates. Lending Club's longest
# loans run five years, so every loan issued up to this month had time to finish.
LAST_FINISHED_MONTH = "2013-12"

LOAN_COLUMNS = {
    "issue_d": "issued",
    "loan_amnt": "loan_amount",
    "purpose": "purpose",
    "revenue": "annual_income",
    "dti_n": "debt_to_income",
    "fico_n": "credit_score",
    "emp_length": "years_in_job",
    "home_ownership_n": "home_ownership",
    "addr_state": "state",
    "zip_code": "zip3",
    "Default": "defaulted",
}
# Left out on purpose: title and desc are typed by borrowers and may hold personal details,
# and experience_c has the same value for all but 25 loans.

GENDER = {1: "male", 2: "female"}
EDUCATION = {1: "graduate school", 2: "university", 3: "high school"}
MARITAL_STATUS = {1: "married", 2: "single"}


def checksum_ok(path, md5):
    digest = hashlib.md5()
    with open(path, "rb") as file:
        while chunk := file.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest() == md5


def download():
    RAW.mkdir(parents=True, exist_ok=True)
    for name, (url, md5) in DOWNLOADS.items():
        path = RAW / name
        if not path.exists():
            print(f"Downloading {name} ...")
            urllib.request.urlretrieve(url, path)
        if not checksum_ok(path, md5):
            sys.exit(f"{path} is incomplete or has changed at the source. Delete it and run this again.")


def clean_loans(df):
    """Keep finished loans and the fields known when the borrower applied."""
    df = df[list(LOAN_COLUMNS)].rename(columns=LOAN_COLUMNS)
    df["issued"] = pd.to_datetime(df["issued"], format="%b-%Y")
    df = df[df["issued"] <= pd.Timestamp(LAST_FINISHED_MONTH)].copy()
    # "< 1 year" is 0, "10+ years" is 10 and "NI" (no information) becomes missing.
    years = df["years_in_job"].astype("str").replace("< 1 year", "0 years").str.extract(r"(\d+)")[0]
    df["years_in_job"] = pd.to_numeric(years)
    df["debt_to_income"] = df["debt_to_income"].where(df["debt_to_income"].between(0, 998))
    return df.sort_values("issued", kind="stable").reset_index(drop=True)


def clean_cards(df):
    """Give the UCI columns readable names. Month 1 is the newest, September 2005."""
    names = {"X1": "credit_limit", "X2": "gender", "X3": "education", "X4": "marital_status", "X5": "age", "Y": "defaulted"}
    for month in range(1, 7):
        names |= {f"X{5 + month}": f"repay_status_{month}", f"X{11 + month}": f"bill_{month}", f"X{17 + month}": f"paid_{month}"}
    df = df.rename(columns=names)[list(names.values())].copy()
    df["gender"] = df["gender"].map(GENDER)
    # The dataset uses a few codes its documentation does not explain.
    df["education"] = df["education"].map(EDUCATION).fillna("other")
    df["marital_status"] = df["marital_status"].map(MARITAL_STATUS).fillna("other")
    return df


def describe(raw, loans, cards):
    """Every number about the data that the README may quote."""
    quarter = pd.to_datetime(raw["issue_d"], format="%b-%Y").dt.to_period("Q").astype(str)
    by_quarter = raw.groupby(quarter)["Default"].agg(["size", "mean"])
    return {
        "lending_club": {
            "loans_in_file": len(raw),
            "loans_used": len(loans),
            "first_month": f"{loans['issued'].min():%Y-%m}",
            "last_month": f"{loans['issued'].max():%Y-%m}",
            "defaults": int(loans["defaulted"].sum()),
            "default_rate": round(float(loans["defaulted"].mean()), 4),
            "missing_share": {c: round(float(s), 4) for c, s in loans.isna().mean().items() if s > 0},
            "credit_score_range": [float(loans["credit_score"].min()), float(loans["credit_score"].max())],
            "loan_amount_range": [int(loans["loan_amount"].min()), int(loans["loan_amount"].max())],
            "all_loans_by_quarter": {q: [int(n), round(float(m), 4)] for q, n, m in by_quarter.itertuples()},
        },
        "uci_cards": {
            "customers": len(cards),
            "defaults": int(cards["defaulted"].sum()),
            "default_rate": round(float(cards["defaulted"].mean()), 4),
            "by_gender": cards["gender"].value_counts().to_dict(),
            "age_range": [int(cards["age"].min()), int(cards["age"].max())],
        },
    }


def main():
    download()
    raw = pd.read_csv(RAW / "lending_club.csv", usecols=list(LOAN_COLUMNS))
    loans = clean_loans(raw)
    cards = clean_cards(pd.read_csv(RAW / "uci_cards.csv"))

    summary = describe(raw, loans, cards)
    loans.to_parquet(LOANS, index=False)
    cards.to_parquet(CARDS, index=False)
    SUMMARY.parent.mkdir(exist_ok=True)
    SUMMARY.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")

    shown = summary["lending_club"] | {"all_loans_by_quarter": "see file"}
    print(json.dumps({"lending_club": shown, "uci_cards": summary["uci_cards"]}, indent=2))
    print(f"\nSaved {LOANS}, {CARDS} and {SUMMARY}")


if __name__ == "__main__":
    main()
