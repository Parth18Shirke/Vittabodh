"""The model's inputs. Training and the app both use this file, so they cannot drift apart."""
import numpy as np
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.model_selection import StratifiedKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import FunctionTransformer, OneHotEncoder, StandardScaler, TargetEncoder

SEED = 42

# What a person can enter in the form.
APP_FIELDS = [
    "loan_amount", "purpose", "annual_income", "debt_to_income", "credit_score", "years_in_job", "home_ownership",
]
# Benchmark only. Where someone lives can stand in for race or wealth, so the app never uses it.
FULL_FIELDS = APP_FIELDS + ["state", "zip3"]

SKEWED = ["loan_amount", "annual_income", "loan_to_income"]
PLAIN = ["debt_to_income", "credit_score", "years_in_job"]
CATEGORIES = ["purpose", "home_ownership"]


def derive(df):
    """Add the loan-to-income ratio and cap job length at 10, where the training data stops counting."""
    df = df.copy()
    income = df["annual_income"].where(df["annual_income"] > 0)
    df["loan_to_income"] = df["loan_amount"] / income
    df["years_in_job"] = df["years_in_job"].clip(upper=10)
    return df


def field_of(column):
    """Map a model column such as purpose_car back to the field it came from."""
    column = column.removeprefix("missingindicator_")
    fields = SKEWED + PLAIN + FULL_FIELDS
    if column in fields:
        return column
    return next(f for f in fields if column.startswith(f + "_"))


def preprocessor(fields, for_trees):
    """Everything here is fitted on training data only, because it sits inside the model pipeline."""
    if for_trees:  # XGBoost handles missing values and any scale by itself
        steps = [("numbers", "passthrough", SKEWED + PLAIN)]
    else:
        fill = lambda: SimpleImputer(strategy="median", add_indicator=True)
        log = FunctionTransformer(np.log1p, feature_names_out="one-to-one")
        steps = [
            ("skewed", make_pipeline(log, fill(), StandardScaler()), SKEWED),
            ("plain", make_pipeline(fill(), StandardScaler()), PLAIN),
        ]
    steps.append(("categories", OneHotEncoder(handle_unknown="ignore", sparse_output=False, dtype="float32"), CATEGORIES))
    places = [f for f in ("state", "zip3") if f in fields]
    if places:  # hundreds of values: use each place's default rate, learned across folds to avoid leakage
        folds = StratifiedKFold(5, shuffle=True, random_state=SEED)
        steps.append(("places", TargetEncoder(target_type="binary", cv=folds), places))
    transformer = ColumnTransformer(steps, verbose_feature_names_out=False)
    return make_pipeline(FunctionTransformer(derive), transformer.set_output(transform="pandas"))
