"""Draw the charts and fill in the tables used in the README, only from the saved results files.

Run: .venv\\Scripts\\python plots.py
"""
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter

RESULTS = Path("results")
BLUE, ORANGE = "#257de0", "#f47230"
INK, MUTED, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
MODELS = {"neural_network": "Neural network", "xgboost": "XGBoost", "logistic_regression": "Logistic regression"}

plt.rcParams.update({
    "font.size": 10, "text.color": INK, "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED,
    "axes.edgecolor": AXIS, "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "grid.color": GRID,
    "axes.axisbelow": True, "legend.frameon": False, "savefig.dpi": 160, "figure.constrained_layout.use": True,
})


def read(name):
    return json.loads((RESULTS / name).read_text(encoding="utf-8"))


def titled(title, size=(7, 3.6)):
    figure, axes = plt.subplots(figsize=size)
    axes.set_title(title, loc="left", fontsize=11, fontweight="bold", pad=12)
    return figure, axes


def save(figure, name):
    figure.savefig(RESULTS / name)
    plt.close(figure)
    print("Saved", RESULTS / name)


def model_comparison(metrics):
    figure, axes = titled("The three models are close, and location adds almost nothing", (7, 2.9))
    for offset, (version, label, color) in enumerate((("FULL", "With state and zip (FULL)", ORANGE), ("APP", "Form fields only (APP)", BLUE))):
        rows = [metrics["test"][version][name] for name in MODELS]
        y = [i + 0.12 - 0.24 * offset for i in range(len(rows))]
        x = [r["roc_auc"] for r in rows]
        error = [[r["roc_auc"] - r["roc_auc_95"][0] for r in rows], [r["roc_auc_95"][1] - r["roc_auc"] for r in rows]]
        axes.errorbar(x, y, xerr=error, fmt="o", color=color, markersize=7, linewidth=2, label=label)
    axes.set_yticks(range(len(MODELS)), MODELS.values(), color=INK)
    axes.set_ylim(-0.5, len(MODELS) - 0.5)
    axes.grid(axis="y", visible=False)
    axes.set_xlabel("ROC-AUC on the test loans, with 95% interval (0.5 = guessing)")
    axes.legend(loc="upper center", bbox_to_anchor=(0.4, -0.25), ncols=2)
    save(figure, "model_comparison.png")


def calibration(metrics):
    figure, axes = titled("When the model says 20%, about 20% default", (4.6, 4.2))
    predicted, actual = zip(*metrics["test_calibration"])
    axes.plot([0, 0.32], [0, 0.32], color=AXIS, linewidth=1.5, zorder=1)
    axes.annotate("perfect", (0.265, 0.268), color=MUTED, rotation=43, ha="center", va="bottom")
    axes.scatter(predicted, actual, color=BLUE, s=50, zorder=2)
    axes.set(xlabel="Predicted risk (test loans in 10 equal groups)", ylabel="Share that defaulted", xlim=(0, 0.32), ylim=(0, 0.32))
    for axis in (axes.xaxis, axes.yaxis):
        axis.set_major_formatter(PercentFormatter(1, decimals=0))
    save(figure, "calibration.png")


def tradeoff(metrics):
    figure, axes = titled("Approving fewer people lowers defaults")
    share, rate = zip(*metrics["test_tradeoff"])
    chosen = metrics["test"]["APP"][metrics["app_winner"]]
    x, y = chosen["approval_rate"], chosen["default_rate_if_approved"]
    axes.axhline(rate[-1], color=AXIS, linewidth=1.5)
    axes.annotate(f"approve everyone: {rate[-1]:.1%}", (0.05, rate[-1]), xytext=(0, 5), textcoords="offset points", color=MUTED)
    axes.plot(share, rate, color=BLUE, linewidth=2)
    axes.scatter([x], [y], color=BLUE, s=70, zorder=3, edgecolor="white", linewidth=2)
    axes.annotate(f"chosen cut-off: approve {x:.0%},\n{y:.1%} of them default", (x, y), xytext=(12, -26), textcoords="offset points", color=INK)
    axes.set(xlabel="Share of applicants approved, safest first (test loans)", ylabel="Defaults among approved", xlim=(0, 1.02), ylim=(0, 0.18))
    for axis in (axes.xaxis, axes.yaxis):
        axis.set_major_formatter(PercentFormatter(1, decimals=0))
    save(figure, "tradeoff.png")


def unfinished_loans(data):
    figure, axes = titled("Why loans issued after 2013 are left out")
    quarters = {q: v for q, v in data["lending_club"]["all_loans_by_quarter"].items() if q >= "2010"}
    names, rates = list(quarters), [rate for _, rate in quarters.values()]
    cut = names.index("2014Q1")
    axes.plot(range(cut), rates[:cut], color=BLUE, linewidth=2)
    axes.plot(range(cut - 1, len(names)), rates[cut - 1:], color=ORANGE, linewidth=2)
    axes.annotate("used: every loan\nhad time to finish", (cut / 2 - 0.5, 0.045), color=INK, ha="center")
    axes.annotate("not used: loans still running\nare missing from the file", (cut + 8.5, 0.045), color=INK, ha="center")
    axes.axvline(cut - 0.5, color=AXIS, linewidth=1.5)
    ticks = [i for i, name in enumerate(names) if name.endswith("Q1")]
    axes.set_xticks(ticks, [names[i][:4] for i in ticks])
    axes.set(xlabel="Quarter the loan was issued", ylabel="Default rate in the file", ylim=(0, 0.3))
    axes.yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    save(figure, "unfinished_loans.png")


def fairness(data):
    figure, axes = titled("Approval rates before and after removing gender, age and marital status", (7, 3.7))
    before, after = data["models"]["with_personal_fields"], data["models"]["without_personal_fields"]
    rows = [(split, name) for split in ("by_age", "by_gender") for name in reversed(before[split]["groups"])]
    for y, (split, name) in enumerate(rows):
        a, b = (m[split]["groups"][name]["approval_rate"] for m in (before, after))
        axes.plot([a, b], [y, y], color=AXIS, linewidth=2, zorder=1)
        axes.scatter([a], [y], color=ORANGE, s=50, zorder=2, label="With them" if y == 0 else None)
        axes.scatter([b], [y], color=BLUE, s=50, zorder=2, label="Without them" if y == 0 else None)
    axes.set_yticks(range(len(rows)), [name.capitalize() if split == "by_gender" else f"Age {name}" for split, name in rows], color=INK)
    axes.grid(axis="y", visible=False)
    axes.xaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    axes.set_xlabel("Share approved (UCI credit card data, a separate study from the app model)")
    axes.legend(loc="upper center", bbox_to_anchor=(0.45, -0.18), ncols=2)
    save(figure, "fairness.png")


def readme_tables(metrics, fairness):
    """The README tables by name. They go between <!-- name --> and <!-- end -->."""
    models = ["| Model | ROC-AUC (95% range) | PR-AUC | Precision | Recall | F1 | Brier | Accuracy | Approved |", "|---|---|---|---|---|---|---|---|---|"]
    for name, r in metrics["test"]["APP"].items():
        label = MODELS.get(name, "Approve everyone")
        label = f"**{label} (used in the app)**" if name == metrics["app_winner"] else label
        spread = "" if name == "dummy" else " ({:.3f} to {:.3f})".format(*r["roc_auc_95"])
        scores = " | ".join(f"{r[key]:.3f}" for key in ("pr_auc", "precision", "recall", "f1", "brier"))
        models.append(f"| {label} | {r['roc_auc']:.3f}{spread} | {scores} | {r['accuracy']:.1%} | {r['approval_rate']:.1%} |")
    with_them, without = fairness["models"]["with_personal_fields"], fairness["models"]["without_personal_fields"]
    rows = [
        ("ROC-AUC", *(f"{m['roc_auc']:.3f}" for m in (with_them, without))),
        ("Approval ratio by gender", *(f"{m['by_gender']['approval_ratio']:.3f}" for m in (with_them, without))),
        ("Approval ratio by age", *(f"{m['by_age']['approval_ratio']:.3f}" for m in (with_them, without))),
    ]
    table = ["| | With gender, age and marital status | Without them |", "|---|---|---|"] + ["| " + " | ".join(row) + " |" for row in rows]
    return {"model results": "\n".join(models), "fairness results": "\n".join(table)}


def update_readme(tables):
    path = Path("README.md")
    text = path.read_text(encoding="utf-8")
    for name, table in tables.items():
        before, rest = text.split(f"<!-- {name} -->\n")
        text = f"{before}<!-- {name} -->\n{table}\n<!-- end -->{rest.split('<!-- end -->', 1)[1]}"
    path.write_text(text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    metrics = read("metrics.json")
    model_comparison(metrics)
    calibration(metrics)
    tradeoff(metrics)
    unfinished_loans(read("data_summary.json"))
    fairness(read("fairness.json"))
    update_readme(readme_tables(metrics, read("fairness.json")))
