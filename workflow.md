# Input contracts and review notes

Use UTF-8 CSV with a header. Dates represent end of business day in one timezone, written YYYY-MM-DD. Both commands consume prepared labels. Verify event history, source coverage and label availability upstream. An extract cutoff is the last **fully posted** date.

## FPD7 input

```csv
loan_id,cohort,first_due,segment,fpd7
L001,2024-01,2024-01-12,returning,0
L002,2024-02,2024-02-10,returning,1
L003,2024-02,2024-02-28,new,
```

One row per eligible loan. Use sortable cohort names. Define 1 as an outstanding first instalment at the end of due date + 7 calendar days, using the agreed materiality threshold. Resolve reversals, partial payments and cancellations from the ledger first. Exclude incomplete windows even when a payment has already arrived. Include loans that later cured if they were past due on day 7. Count one loan once. Report null if no window has matured.

The script computes the new rate at old segment weights. Within = Σ old weight × change in rate. Mix = Σ change in weight × new rate. Both are multiplied by 100 for percentage points. This order assigns interaction to mix. A different order can change the split. Reconcile new or disappearing cells before attributing. For sparse cells, compare coarser bands and inspect overlap. If using model-based standardization, average predicted risks for both periods over the same baseline population and report extrapolation. Cluster uncertainty estimates by customer when loans repeat.

## Portfolio checks

- **Current vs Ever DPD.** Current uses one valid snapshot at cutoff. Ever uses the maximum within an explicit history window. A cured loan can count only in Ever. Flag missing snapshots separately. Keep account incidence and balance-weighted delinquency separate. For customer-level views, deduplicate customers after combining their accounts under a documented rule.
- **Vintage.** Compare origination cohorts at the same months on book. Leave immature cells blank. Reconcile cumulative first defaults with incremental events. For loss rates show gross write-offs, matched recoveries, currency conversion and recovery lag separately.
- **Approval waterfall.** Resolve applications, resubmissions, withdrawals and overrides first. Keep one terminal decision per application and retain all reason flags. Use a documented precedence to assign one primary decline reason. Report automatic decisions separately from manual referrals.
- **Policy replay.** Freeze the historical population, apply both rules to identical as-of features and compare four overlap cells. Test exact boundaries, missing values, cool-downs and repeat hits. Report incremental reviews, affected exposure, observable losses and uncertainty. Outcomes on rejected applicants and losses prevented by intervention generally require additional evidence.

## Behavioural PD input

```csv
loan_id,as_of,features_available,dpd,utilization,missed_6m,score_drop_6m,default_12m
S001,2020-06-30,2020-06-30,12,0.83,1,25,0
```

- Supply one independent snapshot per loan for this baseline. Check related borrowers upstream. For monthly panels adapt the split and report repeat borrowers, leakage checks and clustered intervals separately.
- features_available is the latest availability date across all inputs. Use only historical data known by as_of. Reconstruct utilization as drawn / eligible limit, keeping over-limit values above 1. Resolve zero limits explicitly. missed_6m counts prior misses. score_drop_6m is previous score minus current score for a higher-is-better score.
- Exclude defaults present at snapshot. This example defines default as **any** 90+ DPD event in (as_of, anniversary] with a Feb 28 anniversary for leap day. Derive the binary label using EXISTS or MAX over eligible events. Repeated collections records count once. Never assume no event from an incomplete feed. Handle early closure, sale, write-off and restructuring under the agreed target definition.
- The helper requires a complete outcome window and assumes immediate label availability at its end. Training labels must mature before validation begins and validation labels before OOT begins. Extend the gap upstream for reporting lag. The final window may end on the cutoff itself.

## Model review

1. Inspect event counts, missingness, quantiles and bad rates by feature band and month. Identify post-decision fields and data-source changes. Fit transformations on training data only. For scorecards learn bins and WOE inside training folds, pool sparse cells, check stability and expected direction.
2. Compare models using the same eligible rows. The helper selects the smaller validation Brier score, breaking exact ties in favour of logistic. It evaluates that frozen fit once on OOT. No refit or probability correction runs automatically.
3. Report discrimination (AUC, KS), calibration (observed / sum of PDs, band gaps) and probability error (Brier). O/E above 1 means observed defaults exceeded forecast in that sample. Check sample uncertainty and segment composition before proposing recalibration. Fit a logit intercept or slope adjustment on an independent calibration period, then test on untouched future data.
4. For fraud, align label delay with chargeback maturity. Review average precision and precision/recall at fixed capacity. The helper rounds capacity up and calculates expected hits under uniform tie breaking. It does not output a queue. Distinguish a monthly Top 1% from a frozen probability threshold.
5. For scenario analysis, keep ranking tests separate. Convert each scenario's conditional hazards into marginal default probabilities using prior survival before multiplying by period EAD, LGD and discount factors. Weight scenario losses only after the path calculation. Obtain the applicable staging policy, comparable origination benchmark, cash flow assumptions and review criteria before interpreting an IFRS 9 exercise. A 12-month PD alone cannot supply a validated lifetime curve.
