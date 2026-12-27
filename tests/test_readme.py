import json

import plots


def test_the_readme_tables_match_the_results_files():
    text = open("README.md", encoding="utf-8").read()
    tables = plots.readme_tables(plots.read("metrics.json"), plots.read("fairness.json"))
    assert len(tables) == 2
    for name, table in tables.items():
        assert f"<!-- {name} -->\n{table}\n<!-- end -->" in text


def test_the_model_table_shows_the_saved_numbers():
    table = plots.readme_tables(plots.read("metrics.json"), plots.read("fairness.json"))["model results"]
    saved = json.load(open("results/metrics.json"))["test"]["APP"]
    for name in ("dummy", "logistic_regression", "xgboost", "neural_network"):
        row = next(line for line in table.splitlines() if plots.MODELS.get(name, "Approve everyone") in line)
        for key in ("roc_auc", "pr_auc", "precision", "recall", "f1", "brier"):
            assert f"{saved[name][key]:.3f}" in row
        assert f"{saved[name]['accuracy']:.1%}" in row


def test_numbers_in_the_readme_text_match_the_results_files():
    text = " ".join(open("README.md", encoding="utf-8").read().split())
    metrics, fairness = plots.read("metrics.json"), plots.read("fairness.json")
    app, cost, guess = metrics["test"]["APP"][metrics["app_winner"]], metrics["test_cost"], fairness["proxy_check_roc_auc"]
    for sentence in (
        f"tested on {metrics['split']['test']['loans']:,} loans",
        f"cost {cost['model']:,} units, against {cost['approve_everyone']:,} for approving everyone",
        f"approves {app['approval_rate']:.1%} of loans, and {app['default_rate_if_approved']:.1%} of those go unpaid",
        f"If everyone were approved, {metrics['split']['test']['default_rate']:.1%} would",
        f"{fairness['people']:,} credit card customers",
        f"cost only {fairness['roc_auc_cost_of_removing']['cost']} ROC-AUC",
        f"under 30 (ROC-AUC {guess['guess_under_30']:.2f}) and who is male or female ({guess['guess_gender']:.2f})",
    ):
        assert sentence in text, sentence
