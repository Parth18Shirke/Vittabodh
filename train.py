"""Train and compare the default-risk models on Lending Club loans.

Run:   .venv\\Scripts\\python train.py          uses training and validation data only
       .venv\\Scripts\\python train.py --test   also opens the test set, once every choice is made
Writes results/metrics.json, and with --test also models/app_model.joblib.
"""
import argparse
import json
import os
import time
from pathlib import Path

os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "3")

import joblib
import numpy as np
import pandas as pd
from scipy.stats import rankdata
from sklearn.dummy import DummyClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
from sklearn.pipeline import make_pipeline
from xgboost import XGBClassifier

from features import APP_FIELDS, FULL_FIELDS, SEED, preprocessor

METRICS = Path("results/metrics.json")
MODEL = Path("models/app_model.joblib")

VALIDATION_STARTS = "2013-07"
TEST_STARTS = "2013-10"

# Assumption, not a fact from the data: approving a loan that defaults costs the lender this many
# times what it loses by declining a good customer.
COST_RATIO = 5
OTHER_COST_RATIOS = [3, 10]

SIMPLEST_FIRST = ["logistic_regression", "xgboost", "neural_network"]

# Common sense the model must respect, so it can never tell someone that a better credit score hurt them.
# Defaults are flat across years_in_job, so without its rule the model turned noise into reasons.
DIRECTIONS = {
    "credit_score": -1, "annual_income": -1, "years_in_job": -1, "debt_to_income": 1, "loan_amount": 1, "loan_to_income": 1,
}


def split_by_date(loans):
    """Train on the past, choose on the next quarter, test on the quarter after that."""
    issued = loans["issued"]
    validation, test = pd.Timestamp(VALIDATION_STARTS), pd.Timestamp(TEST_STARTS)
    return loans[issued < validation], loans[(issued >= validation) & (issued < test)], loans[issued >= test]


def log_odds(p):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return np.log(p / (1 - p))


def fit_platt(scores, defaulted):
    """Calibration: risk = sigmoid(slope * score + intercept)."""
    fit = LogisticRegression(alpha=0).fit(np.asarray(scores).reshape(-1, 1), defaulted)
    return float(fit.coef_[0, 0]), float(fit.intercept_[0])


def calibrated(scores, platt):
    return 1 / (1 + np.exp(-(platt[0] * scores + platt[1])))


def cheapest_threshold(defaulted, risk, cost_ratio):
    """Decline at or above the risk that makes missed defaults plus lost good customers cheapest."""
    order = np.argsort(-risk, kind="stable")
    risk, defaulted = risk[order], np.asarray(defaulted)[order]
    declined_good = np.cumsum(defaulted == 0)
    approved_bad = defaulted.sum() - np.cumsum(defaulted == 1)
    cost = declined_good + cost_ratio * approved_bad
    last_of_tie = np.append(risk[1:] != risk[:-1], True)  # equal risks must get the same decision
    cost, risk = cost[last_of_tie], risk[last_of_tie]
    if cost_ratio * defaulted.sum() <= cost.min():
        return 1.0  # approving everyone is cheapest
    return float(risk[np.argmin(cost)])


def evaluate(defaulted, risk, threshold):
    """Metrics with default as the positive class. Declined means risk at or above the threshold."""
    defaulted, declined = np.asarray(defaulted) == 1, risk >= threshold
    caught, lost = int((defaulted & declined).sum()), int((~defaulted & declined).sum())
    missed, good = int((defaulted & ~declined).sum()), int((~defaulted & ~declined).sum())
    precision = caught / (caught + lost) if caught + lost else 0.0
    recall = caught / (caught + missed)
    out = {
        "roc_auc": roc_auc_score(defaulted, risk),
        "pr_auc": average_precision_score(defaulted, risk),
        "brier": brier_score_loss(defaulted, risk),
        "precision": precision,
        "recall": recall,
        "f1": 2 * precision * recall / (precision + recall) if caught else 0.0,
        "accuracy": (caught + good) / len(risk),
        "approval_rate": (good + missed) / len(risk),
        "default_rate_if_approved": missed / (missed + good) if missed + good else 0.0,
    }
    out = {name: round(float(value), 4) for name, value in out.items()}
    return out | {"confusion_matrix": {
        "good_approved": good, "good_declined": lost, "default_approved": missed, "default_declined": caught,
    }}


def auc_with_covariance(defaulted, scores):
    """ROC-AUC of several models on the same loans, with their covariance (DeLong's method)."""
    defaulted, scores = np.asarray(defaulted) == 1, np.asarray(scores, dtype="float64")
    bad, good = scores[:, defaulted], scores[:, ~defaulted]
    ranks = rankdata(np.hstack([bad, good]), axis=1)
    beats_good = (ranks[:, : bad.shape[1]] - rankdata(bad, axis=1)) / good.shape[1]
    beaten_by_bad = 1 - (ranks[:, bad.shape[1]:] - rankdata(good, axis=1)) / bad.shape[1]
    covariance = np.cov(beats_good) / bad.shape[1] + np.cov(beaten_by_bad) / good.shape[1]
    return beats_good.mean(axis=1), np.atleast_2d(covariance)


def pick_winner(defaulted, scores):
    """Highest ROC-AUC, except that a model statistically tied with it wins if it is simpler."""
    names = [name for name in SIMPLEST_FIRST if name in scores]
    auc, cov = auc_with_covariance(defaulted, [scores[name] for name in names])
    top = int(np.argmax(auc))
    for i, name in enumerate(names):
        error = np.sqrt(max(cov[i, i] + cov[top, top] - 2 * cov[i, top], 0))
        if auc[top] - auc[i] <= 1.96 * error:
            return name


# --- The four models. Each returns (settings chosen on validation data, function that scores loans). ---

def train_dummy(train, valid, fields):
    model = DummyClassifier(strategy="prior").fit(train[fields], train["defaulted"])
    return {}, model, lambda loans: log_odds(model.predict_proba(loans[fields])[:, 1])


def train_logistic(train, valid, fields):
    best = None
    for alpha in (1, 10, 100):
        model = make_pipeline(preprocessor(fields, for_trees=False), LogisticRegression(alpha=alpha, max_iter=2000))
        model.fit(train[fields], train["defaulted"])
        auc = roc_auc_score(valid["defaulted"], model.decision_function(valid[fields]))
        if best is None or auc > best[0]:
            best = auc, alpha, model
    _, alpha, model = best
    return {"alpha": alpha}, model, lambda loans: model.decision_function(loans[fields])


def train_xgboost(train, valid, fields):
    prepare = preprocessor(fields, for_trees=True)
    x_train, x_valid = prepare.fit_transform(train[fields], train["defaulted"]), prepare.transform(valid[fields])
    best = None
    for depth in (3, 4, 5):
        model = XGBClassifier(
            n_estimators=1000, learning_rate=0.1, max_depth=depth, min_child_weight=100, subsample=0.8,
            colsample_bytree=0.8, reg_lambda=5, monotone_constraints=DIRECTIONS, early_stopping_rounds=30,
            eval_metric="auc", random_state=SEED,
        )
        model.fit(x_train, train["defaulted"], eval_set=[(x_valid, valid["defaulted"])], verbose=False)
        if best is None or model.best_score > best[0]:
            best = model.best_score, model
    model = best[1]
    settings = {k: model.get_params()[k] for k in ("max_depth", "learning_rate")}
    settings["trees"] = model.best_iteration + 1
    return settings, (prepare, model), lambda loans: model.predict(prepare.transform(loans[fields]), output_margin=True)


def train_network(train, valid, fields):
    import keras

    keras.utils.set_random_seed(SEED)
    prepare = preprocessor(fields, for_trees=False)
    x_train = prepare.fit_transform(train[fields], train["defaulted"]).to_numpy("float32")
    x_valid = prepare.transform(valid[fields]).to_numpy("float32")
    best = None
    for units in ((32,), (64, 32)):
        layers = [keras.Input((x_train.shape[1],))]
        for size in units:
            layers += [keras.layers.Dense(size, activation="relu"), keras.layers.Dropout(0.2)]
        model = keras.Sequential(layers + [keras.layers.Dense(1)])  # outputs log-odds
        model.compile(
            optimizer=keras.optimizers.Adam(1e-3), loss=keras.losses.BinaryCrossentropy(from_logits=True),
            metrics=[keras.metrics.AUC(name="auc", from_logits=True)],
        )
        stop = keras.callbacks.EarlyStopping("val_auc", mode="max", patience=3, restore_best_weights=True)
        model.fit(
            x_train, train["defaulted"].to_numpy("float32"), batch_size=2048, epochs=30, verbose=0, callbacks=[stop],
            validation_data=(x_valid, valid["defaulted"].to_numpy("float32")),
        )
        auc = roc_auc_score(valid["defaulted"], np.asarray(model(x_valid, training=False)).ravel())
        if best is None or auc > best[0]:
            best = auc, units, model
    _, units, model = best
    score = lambda loans: np.asarray(model(prepare.transform(loans[fields]).to_numpy("float32"), training=False)).ravel()
    return {"hidden_units": list(units)}, (prepare, model), score


TRAINERS = {
    "dummy": train_dummy, "logistic_regression": train_logistic, "xgboost": train_xgboost, "neural_network": train_network,
}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--test", action="store_true", help="open the test set and save the winning app model")
    use_test = parser.parse_args().test

    loans = pd.read_parquet("data/loans.parquet")
    train, valid, test = split_by_date(loans)
    months = lambda part: f"{part['issued'].min():%Y-%m} to {part['issued'].max():%Y-%m}"
    results = {
        "split": {
            name: {"months": months(part), "loans": len(part), "default_rate": round(float(part["defaulted"].mean()), 4)}
            for name, part in (("train", train), ("validation", valid), ("test", test))
        },
        "cost_ratio": COST_RATIO,
        "validation": {},
    }
    print(json.dumps(results["split"], indent=2))

    fitted = {}
    for version, fields in (("APP", APP_FIELDS), ("FULL", FULL_FIELDS)):
        results["validation"][version] = {}
        for name, trainer in TRAINERS.items():
            started = time.time()
            settings, model, score = trainer(train, valid, fields)
            scores = score(valid)
            # A constant score has nothing to calibrate, so the dummy keeps the training default rate.
            platt = (1.0, 0.0) if name == "dummy" else fit_platt(scores, valid["defaulted"])
            risk = calibrated(scores, platt)
            threshold = cheapest_threshold(valid["defaulted"], risk, COST_RATIO)
            metrics = evaluate(valid["defaulted"], risk, threshold)
            results["validation"][version][name] = metrics | {"threshold": round(threshold, 4), "settings": settings}
            fitted[version, name] = model, score, platt, threshold
            print(f"{version:5}{name:20} ROC-AUC {metrics['roc_auc']:.4f}  PR-AUC {metrics['pr_auc']:.4f}  "
                  f"Brier {metrics['brier']:.4f}  {settings}  {time.time() - started:.0f}s", flush=True)

    app = results["validation"]["APP"]
    winner = pick_winner(valid["defaulted"], {name: fitted["APP", name][1](valid) for name in SIMPLEST_FIRST})
    results["highest_validation_auc"] = max(app, key=lambda name: app[name]["roc_auc"])
    results["app_winner"] = winner
    _, score, platt, threshold = fitted["APP", winner]
    risk = calibrated(score(valid), platt)
    results["cost_options"] = {}
    for ratio in sorted([COST_RATIO, *OTHER_COST_RATIOS]):
        option = cheapest_threshold(valid["defaulted"], risk, ratio)
        metrics = evaluate(valid["defaulted"], risk, option)
        results["cost_options"][ratio] = {"threshold": round(option, 4)} | {
            k: metrics[k] for k in ("approval_rate", "default_rate_if_approved", "precision", "recall")}
        print(f"cost ratio {ratio:>2}: {results['cost_options'][ratio]}")
    print("highest ROC-AUC:", results["highest_validation_auc"], "| winner after the tie rule:", winner)

    if use_test:
        finish(results, fitted, winner, train, test)
    METRICS.parent.mkdir(exist_ok=True)
    METRICS.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print("Saved", METRICS)


def finish(results, fitted, winner, train, test):
    """Open the test set: score every model once, then save the app model exactly as it was tested."""
    defaulted = test["defaulted"].to_numpy()
    results["test"] = {}
    for (version, name), (_, score, platt, threshold) in fitted.items():
        risk = calibrated(score(test), platt)
        metrics = evaluate(defaulted, risk, threshold)
        auc, covariance = auc_with_covariance(defaulted, [risk])
        margin = 1.96 * np.sqrt(covariance[0, 0])
        metrics["roc_auc_95"] = [round(float(auc[0] - margin), 4), round(float(auc[0] + margin), 4)]
        results["test"].setdefault(version, {})[name] = metrics
        print(f"TEST {version:5}{name:20} ROC-AUC {metrics['roc_auc']:.4f} {metrics['roc_auc_95']}  Brier {metrics['brier']:.4f}")

    (prepare, model), score, platt, threshold = fitted["APP", winner]
    risk = calibrated(score(test), platt)
    declined = risk >= threshold
    cost = int((~declined & (defaulted == 1)).sum()) * COST_RATIO + int((declined & (defaulted == 0)).sum())
    results["test_cost"] = {
        "unit": "one declined good customer",
        "model": cost,
        "approve_everyone": int(defaulted.sum()) * COST_RATIO,
        "decline_everyone": int((defaulted == 0).sum()),
    }
    bins = pd.DataFrame({"risk": risk, "defaulted": defaulted}).groupby(pd.qcut(risk, 10, labels=False))
    results["test_calibration"] = [
        [round(float(r), 4), round(float(d), 4)] for r, d in bins[["risk", "defaulted"]].mean().itertuples(index=False)]
    bad_so_far = np.cumsum(defaulted[np.argsort(risk, kind="stable")])
    results["test_tradeoff"] = [
        [share, round(float(bad_so_far[int(len(risk) * share) - 1] / int(len(risk) * share)), 4)]
        for share in np.round(np.arange(0.05, 1.001, 0.05), 2).tolist()]

    MODEL.parent.mkdir(exist_ok=True)
    numbers = train[APP_FIELDS].select_dtypes("number")
    joblib.dump({
        "prepare": prepare,
        "model": model,
        "platt": platt,
        "threshold": threshold,
        "ranges": {c: [float(numbers[c].min()), float(numbers[c].max())] for c in numbers},
        "categories": {c: sorted(train[c].unique()) for c in ("purpose", "home_ownership")},
    }, MODEL, compress=3)
    print(json.dumps(results["test_cost"]), f"\nSaved {MODEL} ({MODEL.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
