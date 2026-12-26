"""Shows that the v1 labels are a formula, not real loan outcomes.

LoanApproved is 1 exactly when a weighted sum of the inputs is above 825, so a
high v1 accuracy only means a model re-learned that sum.

Run:   .venv\Scripts\python archive\v1\check_labels.py   (from the project root)
Needs: pandas, scikit-learn, tensorflow
"""
import os
from pathlib import Path

os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "3")

import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import LabelEncoder, StandardScaler

HERE = Path(__file__).parent
df = pd.read_csv(HERE / "Loan_Prediction_dataset.csv").drop(columns="CustomerID")
y = df.pop("LoanApproved")

score = (
    df.CreditScore
    + 0.0015 * df.MonthlyIncome
    + 7.5 * df.YearsExperience
    + 12 * df.CurrentJobDuration
    + 0.00003 * (df.SavingsBalance + df.InvestmentValue + df.CollateralValue)
    - 180 * df.PastDefaults
    - 22.5 * df.LatePayments
    - 45 * df.ExistingLoans
    - 0.0015 * df.ExistingEMI
    - 0.00005 * df.LoanAmount
)
matches = int(((score > 825) == (y == 1)).sum())
print(f"Formula matches {matches:,} of {len(y):,} labels")
print(f"Highest rejected score {score[y == 0].max():.3f}, lowest approved score {score[y == 1].min():.3f}")

# Same preprocessing and split as the v1 notebook, including its mistake of
# fitting the scaler on all rows, so the numbers compare with the v1 result.
for col in df.select_dtypes(exclude="number"):
    df[col] = LabelEncoder().fit_transform(df[col])
X = StandardScaler().fit_transform(df)
X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42, stratify=y)

print(f"\nAccuracy on the v1 test split ({len(y_test):,} rows)")
print(f"  Always reject        {(y_test == 0).mean():.2%}")
logreg = LogisticRegression(max_iter=1000).fit(X_train, y_train)
print(f"  Logistic regression  {logreg.score(X_test, y_test):.2%}")

from tensorflow import keras  # imported late: it is slow to load

network = keras.models.load_model(HERE / "loan_approval_dl_model.keras")
approved = network.predict(X_test, verbose=0).ravel() > 0.5
print(f"  v1 neural network    {(approved == y_test).mean():.2%}")
