---
name: credit-risk-workflow
description: Analyze application decisions, portfolio changes and behavioural PD. Use for decline precedence, rule overlap, score coverage, policy replay, FPD7, Vintage, DPD, OOT calibration, 拒绝原因优先级、审批率变化、策略回测、首逾归因、信贷风控建模和时间外验证。
---

# Credit risk workflow

Work in the user's language. In Chinese, keep technical names such as Vintage, OOT, KS and Brier score where useful. Start with the decision the user needs to make. Run only the relevant track.

## Establish the denominator and the clock

- Inspect the supplied schema, data dictionary and existing query before requesting more information. Record entity, unique key, business timezone, snapshot grain, reporting cutoff, eligibility, numerator and outcome window. Surface conflicting definitions and quantify their impact when possible.
- Reconcile row counts, distinct keys and exposure before and after each join. Resolve revisions using the last record **available at the decision time** with a deterministic tie breaker. Aggregate events before joining. Stop affected estimates if duplicate keys, unresolved censoring or ambiguous labels remain.
- Use [the data contract](workflow.md) to map a local extract into the helper. Keep source files untouched. Inspect missingness, ranges and outliers before fitting. Never infer a clean payment from a missing outcome. If only a question or schema is available, give a query or design and label any example as synthetic.

## Choose the analysis

**Application decisions.** Use [application inputs](workflow.md#application-decisions) for decline attribution, score distributions and policy comparisons. For a fictional example run `python3 risk.py decisions --demo`. For a local extract run `python3 risk.py decisions --csv applications.csv --cutoff YYYY-MM-DD --order A,B,C` with the actual precedence list. Add `--compare-order C,A,B` only to test a different attribution order. Filter with `--market` and `--product` as needed. Never infer ranking from the order of logged events.

- Reconcile exclusions, resolved decisions and primary counts. Report missing scores separately. For a reason show primary count divided by declines and by resolved applications. Compare those figures with all hits and sole hits.
- Separate reassignments under a different priority from approval changes under a different policy. Show both directions of migration and the net change in percentage points. If candidate decisions are unavailable, omit the migration estimate. If investigating a trend, compare disjoint extracts with the same definitions and order, then check coverage, product mix and policy versions before attributing cause.

**Portfolio movement.** Start with counts and rates on equally mature cohorts. Investigate posting delays, retries, refunds, policy and channel changes before attributing a trend. For FPD7 run `python3 risk.py fpd loans.csv --cutoff YYYY-MM-DD --cohorts OLD NEW`. Use stable segments such as new/returning × channel × score band. Report the new rate under the old mix, both contributions in percentage points and the segments driving them. Check they sum to the observed change. For DPD, Vintage and policy simulations follow [portfolio checks](workflow.md#portfolio-checks).

**Model development.** Specify the target before feature engineering. Audit point-in-time availability and outcome completeness. Use `python3 risk.py model snapshots.csv --cutoff YYYY-MM-DD --validation YYYY-MM-DD --oot YYYY-MM-DD` for the documented 12-month target. Compare logistic and boosting on validation. Keep the final OOT cohort sealed until the selection rule and features are frozen. If the user needs experiments, run training and validation only in a separate working script and withhold OOT rows. Use [model review](workflow.md#model-review) for other objectives, recalibration, fraud and scenario work.

**Existing model review.** Keep supplied scores fixed. Verify direction, scale and score date. For probabilities call `risk.metrics(labels, probabilities, fraction)` on each mature cohort. Keep raw ranks out of probability metrics. Show observed and expected counts by band, then test for drift, calibration issues and operational capacity separately.

## Execute and report

Resolve risk.py relative to this SKILL.md. For an explicit demo run `python3 risk.py demo`. Keep user extracts and outputs outside the skill directory. For each run record input version, cutoff, exclusions, split dates, feature set, estimator settings and package versions. If a check fails, isolate the offending records, fix a verified mapping problem and rerun the failed step. Do not weaken checks or tune on OOT to improve a result.

Lead with the finding and its size. Show denominators, the strongest alternative explanation and the next test that could change the recommendation. Separate measured effects from hypotheses. Report unavailable results as such. Deliver aggregate evidence and reproducible code for human review. Keep account actions and model deployment outside this analysis.
