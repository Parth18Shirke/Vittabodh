"""Fairness study on the UCI credit card data, which records gender and age.

The app's own model cannot be checked this way, because Lending Club publishes neither.
This study shows the method, and what removing those columns does and does not achieve.

Run:    .venv\\Scripts\\python fairness.py
Writes: results/fairness.json
"""
import json
from pathlib import Path

import pandas as pd
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import StratifiedKFold, cross_val_predict
from xgboost import XGBClassifier

from features import SEED
from train import COST_RATIO, auc_with_covariance

OUTPUT = Path("results/fairness.json")
PERSONAL = ["gender", "age", "marital_status"]
# With calibrated risk, declining is cheaper than approving once risk passes 1 / (1 + cost ratio).
THRESHOLD = 1 / (1 + COST_RATIO)


def age_band(age):
    return pd.cut(age, [0, 29, 39, 49, 59, 200], labels=["21-29", "30-39", "40-49", "50-59", "60+"]).astype(str)


def group_report(people, column, threshold):
    """Compare groups. Declined means risk at or above the threshold."""
    groups = {}
    for name, group in people.groupby(column):
        declined, defaulted = group["risk"] >= threshold, group["defaulted"] == 1
        groups[str(name)] = {
            "people": len(group),
            "default_rate": round(float(defaulted.mean()), 4),
            "approval_rate": round(float((~declined).mean()), 4),
            "defaults_caught": round(float(declined[defaulted].mean()), 4),  # true positive rate
            "good_customers_declined": round(float(declined[~defaulted].mean()), 4),  # false positive rate
            "roc_auc": round(float(roc_auc_score(defaulted, group["risk"])), 4),
        }
    rates = [g["approval_rate"] for g in groups.values()]
    ratio = min(rates) / max(rates)
    return {"groups": groups, "approval_ratio": round(ratio, 4), "passes_four_fifths_rule": ratio >= 0.8}


def out_of_fold(x, y):
    """Predict each person with a model that never saw them, so every group can be measured in full."""
    x = x.astype({c: "category" for c in x.select_dtypes(exclude="number")})
    model = XGBClassifier(
        n_estimators=150, learning_rate=0.05, max_depth=4, min_child_weight=20, subsample=0.8, colsample_bytree=0.8,
        enable_categorical=True, random_state=SEED,
    )
    folds = StratifiedKFold(5, shuffle=True, random_state=SEED)
    return cross_val_predict(model, x, y, cv=folds, method="predict_proba")[:, 1]


def main():
    cards = pd.read_parquet("data/cards.parquet")
    defaulted = cards["defaulted"]
    everything = cards.drop(columns="defaulted")
    without = everything.drop(columns=PERSONAL)
    results = {"people": len(cards), "threshold": round(THRESHOLD, 4), "removed": PERSONAL, "models": {}}

    risks = {"with_personal_fields": out_of_fold(everything, defaulted), "without_personal_fields": out_of_fold(without, defaulted)}
    for name, risk in risks.items():
        people = pd.DataFrame({
            "gender": cards["gender"], "age_band": age_band(cards["age"]), "defaulted": defaulted, "risk": risk})
        results["models"][name] = {
            "roc_auc": round(float(roc_auc_score(defaulted, risk)), 4),
            "average_risk": round(float(risk.mean()), 4),
            "approval_rate": round(float((risk < THRESHOLD).mean()), 4),
            "by_gender": group_report(people, "gender", THRESHOLD),
            "by_age": group_report(people, "age_band", THRESHOLD),
        }

    auc, cov = auc_with_covariance(defaulted, list(risks.values()))
    margin = 1.96 * (cov[0, 0] + cov[1, 1] - 2 * cov[0, 1]) ** 0.5
    cost = auc[0] - auc[1]
    results["roc_auc_cost_of_removing"] = {"cost": round(float(cost), 4), "95": [round(float(cost - margin), 4), round(float(cost + margin), 4)]}
    # 0.5 would mean the remaining columns say nothing about the removed ones.
    results["proxy_check_roc_auc"] = {
        "guess_gender": round(float(roc_auc_score(cards["gender"] == "female", out_of_fold(without, cards["gender"] == "female"))), 4),
        "guess_under_30": round(float(roc_auc_score(cards["age"] < 30, out_of_fold(without, cards["age"] < 30))), 4),
    }
    OUTPUT.parent.mkdir(exist_ok=True)
    OUTPUT.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")

    for name, model in results["models"].items():
        print(f"\n{name}: ROC-AUC {model['roc_auc']}, approval rate {model['approval_rate']:.1%}")
        for split in ("by_gender", "by_age"):
            print(pd.DataFrame(model[split]["groups"]).T.to_string())
            print(f"  approval ratio {model[split]['approval_ratio']}, passes four-fifths rule: {model[split]['passes_four_fifths_rule']}")
    print("\nCost of removing them:", results["roc_auc_cost_of_removing"])
    print("Proxy check:", results["proxy_check_roc_auc"], f"\nSaved {OUTPUT}")


if __name__ == "__main__":
    main()
