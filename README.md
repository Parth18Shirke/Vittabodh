# VittaBodha

A web app that estimates the risk that a loan goes unpaid, makes a decision, and shows every point behind it.

> Research demo, not credit advice. Do not use it for a real lending decision.

![The form: sliders on the left, the decision and the five parts of the score on the right](results/app.png)

## How it works

```mermaid
flowchart LR
  D[(US loans<br/>2007 to 2013)] --> P[prepare_data.py] --> T[train.py<br/>compares 4 models] --> M[(app_model.joblib)]
  M --> S[scoring.py<br/>risk, decision, score]
  B[Browser] <-->|answers and<br/>login token| A[app.py]
  A <--> S
  A --> E[explain.py<br/>template or LLM]
  A <--> F[(Firestore<br/>history, public keys)]
```

- **One pipeline.** The app loads the exact pipeline that training saved, so both treat an answer the same way.
- **The score cannot contradict the decision.** ELRS (Explainable Loan Risk Score) runs from 0 to 100, and 50 is always the
  cut-off. Each time the odds of default double, the score drops by 15 points. The points come from TreeSHAP and add up to the score.
- **The model must follow common sense.** A better credit score, more income, less debt, a smaller loan or more years in the job can
  never raise the risk. Without that rule, the model turned random noise about job length into reasons.
- **The answer follows the slider.** While a slider moves, the real model on the server scores the loan again, up to five times a second.
  The tile with the biggest effect comes first, and an earlier score stays on the scale to compare with. Nothing is stored until Save is pressed.
- **The language model only explains.** It gets the finished numbers, never a name or email. If it is slow, fails, or mentions a
  number it was not given, a fixed template is used instead. By default no language model is used at all.
- **The server checks everything.** It verifies the Firebase token and a confirmed email on every private route, checks the admin
  role itself, and checks every answer. Browsers cannot reach the database.
- **Fingerprint sign-in without fingerprints.** After signing in once, people can turn on a passkey and use their fingerprint, face or
  device PIN next time. The device signs a one-time code and the server checks it with a public key, which is all it stores.
- **People can leave.** Anyone can delete their history or their whole account. The privacy page lists what is stored, where, and for how long.

## Results

Models were trained on loans issued up to June 2013, tuned on July to September, and tested on 43,859 loans from October to
December 2013. The test loans were first opened after every choice was made. That run was then repeated twice, and both times are
worth knowing about: once to fix a bug in the "approve everyone" row, and once after adding the rule that more years in a job can
never raise the risk. The rule was chosen on validation data. It moved the app model's test ROC-AUC from 0.6491 to 0.6490.
A positive is a loan that went unpaid.

<!-- model results -->
| Model | ROC-AUC (95% range) | PR-AUC | Precision | Recall | F1 | Brier | Accuracy | Approved |
|---|---|---|---|---|---|---|---|---|
| Approve everyone | 0.500 | 0.155 | 0.000 | 0.000 | 0.000 | 0.131 | 84.5% | 100.0% |
| Logistic regression | 0.647 (0.640 to 0.654) | 0.239 | 0.229 | 0.516 | 0.317 | 0.126 | 65.6% | 65.1% |
| **XGBoost (used in the app)** | 0.649 (0.642 to 0.656) | 0.240 | 0.225 | 0.560 | 0.321 | 0.126 | 63.3% | 61.5% |
| Neural network | 0.650 (0.643 to 0.657) | 0.240 | 0.223 | 0.575 | 0.322 | 0.126 | 62.5% | 60.2% |
<!-- end -->

**This is a hard problem, and the scores are modest.** An ROC-AUC of 0.5 is guessing and 1 is perfect. The form asks only seven
questions, and people who repay often look like people who do not.

- **Why XGBoost?** The network scored slightly higher on validation data, but the gap was too small to be more than chance (DeLong
  test). The rule, set before the test, was that a simpler model wins a tie.
- **Why is accuracy lower than approving everyone?** The cut-off assumes that one unpaid loan costs as much as turning away five
  good customers. That 5 to 1 ratio is my assumption, not data. Under it, the model's mistakes cost 28,012 units,
  against 33,910 for approving everyone.
- **What does it change?** It approves 61.5% of loans, and 11.1% of those go unpaid. If everyone were approved, 15.5% would.

![Predicted risk against what really happened](results/calibration.png)

## Fairness

Lending Club's data has no gender or age, so **bias in the app's own model cannot be measured**. To study the question I trained a
separate model on 30,000 credit card customers in Taiwan, where both are recorded.

<!-- fairness results -->
| | With gender, age and marital status | Without them |
|---|---|---|
| ROC-AUC | 0.784 | 0.783 |
| Approval ratio by gender | 0.876 | 0.925 |
| Approval ratio by age | 0.799 | 0.884 |
<!-- end -->

The approval ratio is the approval rate of the least approved group divided by that of the most approved group. Below 0.800 fails
the common "four-fifths" check, as age did here. Removing the three columns fixed that and cost only 0.0006 ROC-AUC. It did not
remove the bias: the other columns can still partly guess who is under 30 (ROC-AUC 0.70) and who is male or female (0.61).

## Limitations

- **Only granted loans.** The data has no applicants who were turned away, so the model knows nothing about them.
- **Not Indian lending data.** The loans are American, from 2007 to 2013, and use the US FICO score. CIBIL scores do not fit.
- **Not for real decisions.** It is a study project with a modest score and an assumed cost ratio.
- **No loans after 2013.** The dataset leaves out loans that were still running in 2018. Later loans appear only if they ended early,
  so their default rates are misleading ([chart](results/unfinished_loans.png)).
- **Reasons describe the model, not the world.** Changing one answer changes the score. It may not change the real risk.

## Run it

You need Python 3.13 and a free Firebase project with Email or Google sign-in turned on.

```bash
py -3.13 -m venv .venv            # macOS or Linux: python3.13 -m venv .venv
.venv\Scripts\activate            # macOS or Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env            # macOS or Linux: cp .env.example .env
python app.py                     # after filling in the Firebase web config in .env
```

Then open http://localhost:5000. Two parts are optional:

- **History, admin page, deleting data and fingerprint sign-in.** Create a service account key in Firebase (Project settings, Service accounts), keep the file outside
  this folder, and put its path in `.env`. Create a Firestore database in production
  mode and check that its rules match `firestore.rules`. Then run
  `python auth.py admin you@example.com` to make yourself an admin, and sign in again.
  Fingerprint sign-in works at http://localhost:5000, not at 127.0.0.1. For another address, set `APP_ORIGIN` in `.env`.
- **Language model.** Set `LLM_PROVIDER` to `ollama` (runs on your computer) or `hosted` (any service with an OpenAI-style chat
  address), and fill in the other `LLM_` lines.

To repeat the training and the tests:

```bash
pip install -r requirements-train.txt
python prepare_data.py            # downloads both datasets and checks them
python train.py --test
python fairness.py
python plots.py                   # draws the charts and fills in the tables above
python -m pytest
```

## What I learned

- **A great score can mean a broken test.** Version 1 scored 98.8%. Then I found that its data was synthetic and its labels
  came from a formula. That formula reproduces all 20,000 labels, so the network had only learned my own rule.
  `archive/v1/check_labels.py` shows it. I rebuilt the project on real loans, and the honest score is much lower.
- **How you split the data matters.** Testing on later loans is closer to real use than a random split. Looking at default rates by
  date also showed that loans after 2013 were incomplete.
- **A more complex model has to earn its place.** Here the neural network was no better than XGBoost.
- **An explanation must match the decision.** In version 1 the score and the decision came from different rules, so an approved
  loan could be labelled "High Risk". Now both come from the same number.

## Data credits

- Ariza-Garzón, Sanz-Guerrero, Arroyo Gallardo and Lending Club, [Lending Club loan dataset for granting models](https://doi.org/10.5281/zenodo.11295916), CC BY 4.0.
- I-Cheng Yeh, [Default of Credit Card Clients](https://doi.org/10.24432/C55S3H), UCI Machine Learning Repository, CC BY 4.0.

Both datasets were cleaned and changed for this project. The font (Anek Latin, by Ek Type) uses the SIL Open Font License, and Chart.js uses the MIT license.
