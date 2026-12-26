from flask import Flask, jsonify, request, render_template
from flask_cors import CORS
import tensorflow as tf
import numpy as np
import joblib
import google.generativeai as genai
import os

app = Flask(__name__)
CORS(app)

# ─── Configuration ────────────────────────────────────────────────────────────
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "REMOVED")
genai.configure(api_key=GEMINI_API_KEY)
gemini_model = genai.GenerativeModel("gemini-1.5-flash")

# ─── Load ML Artifacts ────────────────────────────────────────────────────────
model    = tf.keras.models.load_model("loan_approval_dl_model.keras")
encoders = joblib.load("label_encoders.pkl")
scaler   = joblib.load("scaler.pkl")

# Categorical columns that need encoding (in order)
CAT_COLS = ["Gender", "MaritalStatus", "Education", "Nationality",
            "Region", "EmploymentType", "IndustrySector", "LoanPurpose", "GuarantorAvailable"]

# All feature columns (same order as training)
FEATURE_COLS = [
    "Age", "Gender", "MaritalStatus", "Education", "Nationality", "Region",
    "EmploymentType", "IndustrySector", "YearsExperience", "MonthlyIncome",
    "MonthlyExpenses", "SavingsBalance", "InvestmentValue", "ExistingEMI",
    "CreditScore", "PastDefaults", "LatePayments", "ExistingLoans",
    "CurrentJobDuration", "Dependents", "LoanAmount", "LoanPurpose",
    "LoanTenure", "CollateralValue", "GuarantorAvailable"
]

# ─── ELRS: Explainable Loan Risk Scoring ──────────────────────────────────────
def compute_elrs(data: dict) -> dict:
    """
    VittaBodha ELRS (Explainable Loan Risk Scoring) model.
    Returns a score 0–100 and breakdown across 5 risk pillars.
    """
    scores = {}

    # 1. Credit Health Pillar (0–25)
    credit = data.get("CreditScore", 300)
    past_defaults = data.get("PastDefaults", 0)
    late_payments = data.get("LatePayments", 0)
    credit_score = max(0, min(25,
        ((credit - 300) / 600) * 18          # credit score contribution
        - past_defaults * 2.5                 # penalise defaults
        - late_payments * 0.5                 # penalise late payments
    ))
    scores["Credit Health"] = round(credit_score, 2)

    # 2. Income & Stability Pillar (0–25)
    monthly_income   = data.get("MonthlyIncome", 0)
    monthly_expenses = data.get("MonthlyExpenses", 0)
    existing_emi     = data.get("ExistingEMI", 0)
    years_exp        = data.get("YearsExperience", 0)
    job_duration     = data.get("CurrentJobDuration", 0)
    loan_amount      = data.get("LoanAmount", 1)
    loan_tenure_months = data.get("LoanTenure", 12) * 12

    net_income   = monthly_income - monthly_expenses - existing_emi
    emi_estimate = loan_amount / max(loan_tenure_months, 1)
    dscr = net_income / max(emi_estimate, 1)   # Debt Service Coverage Ratio
    income_score = max(0, min(25,
        min(dscr / 3, 1) * 12
        + min(years_exp / 20, 1) * 7
        + min(job_duration / 60, 1) * 6
    ))
    scores["Income & Stability"] = round(income_score, 2)

    # 3. Asset & Collateral Pillar (0–20)
    savings       = data.get("SavingsBalance", 0)
    investments   = data.get("InvestmentValue", 0)
    collateral    = data.get("CollateralValue", 0)
    guarantor     = 1 if data.get("GuarantorAvailable", "No") == "Yes" else 0
    asset_ratio   = (savings + investments + collateral) / max(loan_amount, 1)
    asset_score   = max(0, min(20,
        min(asset_ratio / 2, 1) * 16
        + guarantor * 4
    ))
    scores["Asset & Collateral"] = round(asset_score, 2)

    # 4. Debt Burden Pillar (0–15)
    existing_loans = data.get("ExistingLoans", 0)
    debt_score = max(0, min(15,
        15 - existing_loans * 2.5
        - (existing_emi / max(monthly_income, 1)) * 10
    ))
    scores["Debt Burden"] = round(debt_score, 2)

    # 5. Profile Risk Pillar (0–15)
    education_map = {"High School": 0, "Diploma": 1, "Bachelor": 2, "Master": 3, "PhD": 4}
    emp_map       = {"Contract": 0, "Self-Employed": 1, "Business": 2, "Salaried": 3, "Government": 4}
    edu_score  = education_map.get(data.get("Education", "High School"), 0) / 4
    emp_score  = emp_map.get(data.get("EmploymentType", "Contract"), 0) / 4
    age        = data.get("Age", 25)
    age_score  = 1 - abs(age - 38) / 38   # peak at 38
    profile_score = max(0, min(15,
        edu_score * 5 + emp_score * 6 + max(0, age_score) * 4
    ))
    scores["Profile Risk"] = round(profile_score, 2)

    total = round(sum(scores.values()), 2)
    return {"total": total, "pillars": scores, "max": 100}


def preprocess(data: dict) -> np.ndarray:
    """Encode categoricals, build feature vector, scale."""
    row = {}
    for col in FEATURE_COLS:
        val = data.get(col)
        if col in CAT_COLS and col in encoders:
            # handle unseen labels gracefully
            classes = list(encoders[col].classes_)
            val = classes.index(val) if val in classes else 0
        row[col] = val
    X = np.array([[row[c] for c in FEATURE_COLS]], dtype=float)
    X = scaler.transform(X)
    return X


def build_gemini_prompt(data: dict, probability: float, elrs: dict) -> str:
    approved = probability >= 0.5
    verdict  = "APPROVED" if approved else "REJECTED"
    return f"""
You are VittaBodha's AI financial advisor. A loan application has been assessed.

## Applicant Summary
- Age: {data.get('Age')} | Gender: {data.get('Gender')} | Education: {data.get('Education')}
- Employment: {data.get('EmploymentType')} in {data.get('IndustrySector')} for {data.get('YearsExperience')} years
- Monthly Income: ₹{data.get('MonthlyIncome'):,} | Expenses: ₹{data.get('MonthlyExpenses'):,} | EMI: ₹{data.get('ExistingEMI'):,}
- Credit Score: {data.get('CreditScore')} | Past Defaults: {data.get('PastDefaults')} | Late Payments: {data.get('LatePayments')}
- Loan Requested: ₹{data.get('LoanAmount'):,} for {data.get('LoanPurpose')} over {data.get('LoanTenure')} years
- Collateral: ₹{data.get('CollateralValue'):,} | Guarantor: {data.get('GuarantorAvailable')}
- Savings: ₹{data.get('SavingsBalance'):,} | Investments: ₹{data.get('InvestmentValue'):,}
- Existing Loans: {data.get('ExistingLoans')} | Dependents: {data.get('Dependents')}

## ML Model Decision
**Verdict: {verdict}** (Approval Probability: {round(probability*100,1)}%)

## ELRS (Explainable Loan Risk Score): {elrs['total']}/100
- Credit Health: {elrs['pillars']['Credit Health']}/25
- Income & Stability: {elrs['pillars']['Income & Stability']}/25
- Asset & Collateral: {elrs['pillars']['Asset & Collateral']}/20
- Debt Burden: {elrs['pillars']['Debt Burden']}/15
- Profile Risk: {elrs['pillars']['Profile Risk']}/15

## Your Task
Write a concise, empathetic, and professional explanation (3–4 paragraphs) that:
1. Summarises the decision and the key factors that drove it
2. Highlights the applicant's 2–3 strongest positive points
3. If rejected, suggests 2–3 actionable improvements; if approved, notes any risk caveats
4. Ends with an encouraging, human-centred closing sentence

Use plain language. Do NOT use bullet lists — write flowing paragraphs. Address the applicant directly as "you".
"""


# ─── Routes ───────────────────────────────────────────────────────────────────
@app.route("/")
def home():
    return render_template("index.html")


@app.route("/predict", methods=["POST"])
def predict():
    data = request.json
    try:
        X = preprocess(data)
        prediction = model.predict(X)
        probability = float(prediction[0][0])
        result = "Approved" if probability >= 0.5 else "Rejected"
        elrs = compute_elrs(data)

        # Gemini explanation
        prompt = build_gemini_prompt(data, probability, elrs)
        try:
            gemini_response = gemini_model.generate_content(prompt)
            explanation = gemini_response.text
        except Exception as ge:
            explanation = f"AI explanation unavailable: {str(ge)}"

        return jsonify({
            "prediction": result,
            "probability": round(probability, 4),
            "elrs": elrs,
            "explanation": explanation
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500


if __name__ == "__main__":
    app.run(debug=False, use_reloader=False)
