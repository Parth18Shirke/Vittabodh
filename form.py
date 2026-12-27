"""The seven questions in the form. The page is drawn from this list and the server checks answers against it."""
import math

FIELDS = [
    {"name": "loan_amount", "label": "Loan amount", "unit": "US$", "min": 500, "max": 100_000,
     "help": "How much you want to borrow."},
    {"name": "purpose", "label": "What is it for?", "options": {
        "debt_consolidation": "Pay off other debts", "credit_card": "Pay off credit cards", "home_improvement": "Home improvement",
        "major_purchase": "Major purchase", "car": "Car", "medical": "Medical costs", "small_business": "Small business",
        "educational": "Education", "house": "Buying a house", "moving": "Moving home", "wedding": "Wedding",
        "vacation": "Holiday", "renewable_energy": "Renewable energy", "other": "Something else",
    }},
    {"name": "annual_income", "label": "Yearly income before tax", "unit": "US$", "min": 1_000, "max": 10_000_000,
     "help": "All regular income in one year."},
    {"name": "debt_to_income", "label": "Existing debt payments", "unit": "% of monthly income", "min": 0, "max": 100, "decimals": True,
     "help": "Monthly debt payments divided by monthly income. Leave out your mortgage and this new loan."},
    {"name": "credit_score", "label": "Credit score (FICO)", "min": 300, "max": 850,
     "help": "The US FICO score, 300 to 850. An Indian CIBIL score uses a different scale and will not work here."},
    {"name": "years_in_job", "label": "Years in current job", "min": 0, "max": 60, "decimals": True, "optional": True,
     "help": "Optional. A blank answer lowers the score, because borrowers who left it blank defaulted more often."},
    {"name": "home_ownership", "label": "Your home", "options": {
        "RENT": "Rented", "MORTGAGE": "Owned, with a mortgage", "OWN": "Owned outright", "OTHER": "Something else",
    }},
]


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
