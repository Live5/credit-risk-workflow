# Credit Risk Workflow

A Python workflow for credit analysts and Codex. Trace changes in underwriting, explain first-payment delinquency and validate default forecasts on later cohorts.

- **Did approval decisions change, or just their labels?** Separate the effect of changing reason priority from the effect of changing policy. Compare score coverage across markets and products.
- **Why did first-payment delinquency rise?** Hold the customer mix fixed, measure the change within segments and reconcile the movement to the headline rate.
- **Can we trust the PD forecast?** Compare two models in a validation period, then check the selected model against a later cohort.

The Python scripts run locally. The demo uses fictional applications and loans and needs no API key, database or network connection after setup. [Read the skill](SKILL.md) · [Check the input fields](workflow.md) · [Interactive demo in RiskStudio](https://live5.github.io/privatesample/#riskstudio)

RiskStudio is a separate browser project with its own simulated population. This Python workflow reads local CSV files and runs independently.

## Start with an underwriting question

```bash
python3 risk.py decisions --demo
python3 risk.py decisions --demo --market MX --product trade
```

In a synthetic sample of **900 applications**, 436 were declined. Of those, 88 matched multiple rules. Moving the owner score to the top of the reason list changed 64 primary reasons. All 436 declines remained declines.

A separate candidate policy changed **89 decisions**. Looking only at the net change would hide most of the movement.

| Baseline → Candidate | Applications |
| --- | ---: |
| Approved → Approved | 417 |
| Approved → Declined | 47 |
| Declined → Approved | 42 |
| Declined → Declined | 394 |

The candidate declined 441 applications, up 5 or **0.56 percentage points**. The analysis counts switches without assuming how declined applicants would have repaid. [Application schema and worked example](workflow.md#application-decisions)

## Try it in Codex

Clone this repository into your personal skills directory. Use a recent Python environment with scikit-learn for modelling. Application analysis and FPD attribution use only the Python standard library.

```bash
git clone https://github.com/Live5/credit-risk-workflow.git "${CODEX_HOME:-$HOME/.codex}/skills/credit-risk-workflow"
cd "${CODEX_HOME:-$HOME/.codex}/skills/credit-risk-workflow"
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements.txt
python3 risk.py demo
python3 -m unittest -v
```

Start a new Codex session. If the agent uses a different Python interpreter, point it to the environment above.

> $credit-risk-workflow Using the synthetic Mexico sample, move OWNER to first priority. How many declines change their primary reason? Separately compare the two policies and check business score coverage.

> $credit-risk-workflow 用合成数据复盘 FPD7 从 2% 升到 3% 的原因。列出两期分母，固定上期客群结构后再算一次，说明应该先查哪类客户。

> $credit-risk-workflow Compare logistic regression and gradient boosting for 12-month behavioural PD. Show validation Brier scores, OOT calibration by band and default capture at a 1% review budget.

## What the demo reveals

| Segment | January bad / mature | February bad / mature | Change in share |
| --- | ---: | ---: | ---: |
| New | 125 / 2,500 | 234 / 4,500 | 25% → 45% |
| Returning | 75 / 7,500 | 66 / 5,500 | 75% → 55% |
| **All** | **200 / 10,000** | **300 / 10,000** | |

The February rate would be **2.2%** at January weights. Within-segment changes explain 0.2 percentage points and the shift in mix explains 0.8. One February loan has insufficient follow-up. The first investigation is what drove the higher new-customer share.

The PD example uses separate synthetic populations in 2020, 2022 and 2024. A reference run selected logistic regression by validation Brier score (0.07054 vs 0.07192). On 2,000 OOT loans, it ranked risk reasonably well (AUC 0.761, KS 0.396) but forecast about 147 defaults against 173 observed (O/E 1.17). The highest-risk 20 loans contained eight defaults. Investigate calibration and cohort composition before changing a cutoff. Results can vary slightly across package versions.

## Replay from CSV

Run from the repository root. The examples command creates a fresh directory and refuses to overwrite it. Keep real extracts and results outside the repository.

```bash
python3 risk.py examples ../risk-demo
python3 risk.py decisions --csv ../risk-demo/applications.csv --cutoff 2026-06-30 --order VERIFY,HISTORY,NO_FILE,BUSINESS,OWNER --compare-order OWNER,VERIFY,HISTORY,NO_FILE,BUSINESS
python3 risk.py fpd ../risk-demo/loans.csv --cohorts 2024-01 2024-02 --cutoff 2024-03-01
python3 risk.py model ../risk-demo/snapshots.csv --validation 2022-01-01 --oot 2024-01-01 --cutoff 2025-12-31 --review 0.01
```

The CLI reads precomputed outcomes and reports aggregate JSON. Use one snapshot per loan for the PD baseline. Monthly panels need a separate split and repeat-borrower checks. Verify upstream definitions, loan independence, availability dates and reporting lag before using your own data. The skill also guides DPD, Vintage and scenario reviews. Those extensions require case-specific analysis. This repository does not issue credit decisions or produce accounting provisions.
