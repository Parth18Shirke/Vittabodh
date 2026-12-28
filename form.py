"""The seven questions in the form. The page is drawn from this list and the server checks answers against it.

A slider (lowest, highest, step) covers the usual answers. Typing allows everything from min to max.
"""
import math

FIELDS = [
    {"name": "loan_amount", "label": "Loan amount", "unit": "$", "min": 500, "max": 100_000, "slider": (1000, 40000, 500),
     "help": "How much you want to borrow, in US dollars."},
    {"name": "purpose", "label": "What is it for?", "options": {
        "debt_consolidation": "Pay off other debts", "credit_card": "Pay off credit cards", "home_improvement": "Home improvement",
        "major_purchase": "Major purchase", "car": "Car", "medical": "Medical costs", "small_business": "Small business",
        "educational": "Education", "house": "Buying a house", "moving": "Moving home", "wedding": "Wedding",
        "vacation": "Holiday", "renewable_energy": "Renewable energy", "other": "Something else",
    }},
    {"name": "annual_income", "label": "Yearly income before tax", "unit": "$", "min": 1_000, "max": 10_000_000, "slider": (10000, 200000, 1000),
     "help": "All regular income in one year, in US dollars."},
    {"name": "debt_to_income", "label": "Existing debt payments", "unit": "%", "min": 0, "max": 100, "decimals": True, "slider": (0, 40, 1),
     "help": "Monthly debt payments divided by monthly income. Leave out your mortgage and this new loan."},
    {"name": "credit_score", "label": "Credit score (FICO)", "min": 300, "max": 850, "slider": (600, 850, 5),
     "help": "The US FICO score, 300 to 850. An Indian CIBIL score uses a different scale and will not work here."},
    {"name": "years_in_job", "label": "Years in current job", "min": 0, "max": 60, "decimals": True, "optional": True, "slider": (0, 10, 1),
     "help": "Optional. A blank answer lowers the score, because borrowers who left it blank defaulted more often."},
    {"name": "home_ownership", "label": "Your home", "options": {
        "RENT": "Rented", "MORTGAGE": "With a mortgage", "OWN": "Owned outright", "OTHER": "Something else",
    }},
]

PHRASES = {  # the same options as part of a sentence: "Borrow $12,000 to pay off debts, ... and renting."
    "purpose": {
        "debt_consolidation": "pay off debts", "credit_card": "pay off credit cards", "home_improvement": "improve a home",
        "major_purchase": "buy something big", "car": "buy a car", "medical": "pay medical costs", "small_business": "run a small business",
        "educational": "pay for education", "house": "buy a house", "moving": "move home", "wedding": "pay for a wedding",
        "vacation": "go on holiday", "renewable_energy": "add renewable energy", "other": "pay for something else",
    },
    "home_ownership": {"RENT": "renting", "MORTGAGE": "paying a mortgage", "OWN": "owning a home outright", "OTHER": "living some other way"},
}


def check(field, value):
    """Return (clean value, error message). Exactly one of them matters."""
    if value is None or value == "":
        return None, None if field.get("optional") else "Please fill this in."
    if "options" in field:
        known = isinstance(value, str) and value in field["options"]
        return (value, None) if known else (None, "Please choose one of the options.")
    try:
        number = math.nan if isinstance(value, bool) else float(value)
    except (TypeError, ValueError, OverflowError):
        number = math.nan
    if not math.isfinite(number):
        return None, "Please enter a number."
    if not field["min"] <= number <= field["max"]:
        return None, f"Please enter a number from {field['min']:,} to {field['max']:,}."
    return number, None


def validate(answers):
    """Return (application, errors by field). Anything that is not one of the seven questions is ignored."""
    checked = {f["name"]: check(f, answers.get(f["name"])) for f in FIELDS}
    return {n: value for n, (value, _) in checked.items()}, {n: error for n, (_, error) in checked.items() if error}
