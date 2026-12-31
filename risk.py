"""Local credit risk diagnostics. Prints aggregate JSON, never individual scores."""
import argparse
import decisions
import calendar
import csv
import json
import math
import random
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path


def require(ok, message):
    if not ok:
        raise ValueError(message)


def day(s):
    result = date(*map(int, s.split('-')))
    require(result.isoformat() == s, "Use YYYY-MM-DD dates")
    return result


def anniversary(d):
    return d.replace(year=d.year + 1, day=min(d.day, calendar.monthrange(d.year + 1, d.month)[1]))


def read(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        keys = reader.fieldnames
        require(keys and len(keys) == len(set(keys)), "Missing or duplicate CSV header")
        for i, row in enumerate(reader, 2):
            require(None not in row and None not in row.values(), "Malformed row %d" % i)
            yield {k: v.strip() for k, v in row.items()}


def fpd(rows, cutoff, old, new):
    require(old < new, "Supply ordered cohort names (e.g. YYYY-MM)")
    counts = {k: defaultdict(Counter) for k in (old, new)}
    excluded, seen = Counter(), set()
    for r in rows:
        k = r["cohort"]
        if k not in counts:
            excluded["other_cohort"] += 1
            continue
        uid = r["loan_id"]
        require(uid and uid not in seen, "Missing or duplicate loan_id")
        seen.add(uid)
        horizon = day(r["first_due"]) + timedelta(days=7)
        if horizon > cutoff:
            excluded[k + "_immature"] += 1
            continue
        require(r["segment"], "Missing segment")
        require(r["fpd7"] in ("0", "1"), "Missing or invalid mature fpd7")
        counts[k][r["segment"]].update(n=1, bad=int(r["fpd7"]))
    totals = {}
    for k, cells in counts.items():
        n = sum(x["n"] for x in cells.values())
        bad = sum(x["bad"] for x in cells.values())
        totals[k] = dict(n=n, bad=bad, rate=bad/n if n else None)
    out = dict(cohorts=totals, excluded=dict(excluded), cutoff=str(cutoff), decomposition=None)
    if any(not t["n"] for t in totals.values()):
        out["warning"] = "At least one cohort has no mature observations"
        return out
    a, b = counts[old], counts[new]
    delta = 100 * (totals[new]["rate"] - totals[old]["rate"])
    out["delta_pp"] = delta
    if a.keys() != b.keys():
        out["unmatched_segments"] = sorted(a.keys() ^ b.keys())
        out["warning"] = "Unequal support. Reconcile segments before attribution."
        return out
    cells = []
    for group in sorted(a):
        x, y = a[group], b[group]
        w0, w1 = x["n"]/totals[old]["n"], y["n"]/totals[new]["n"]
        r0, r1 = x["bad"]/x["n"], y["bad"]/y["n"]
        cells.append(dict(segment=group, old=dict(x, weight=w0, rate=r0),
                          new=dict(y, weight=w1, rate=r1),
                          within_pp=100*w0*(r1-r0), mix_pp=100*(w1-w0)*r1))
    within = sum(c["within_pp"] for c in cells)
    mix = sum(c["mix_pp"] for c in cells)
    require(abs(delta-within-mix) < 1e-8, "Attribution did not reconcile")
    out["decomposition"] = dict(within_pp=within, mix_pp=mix, cells=cells,
                                new_rate_at_old_mix=totals[old]["rate"] + within/100)
    return out


def summary(y, p):
    expected = math.fsum(p)
    return dict(n=len(y), bad=sum(y), expected=expected, observed_rate=sum(y)/len(y),
                mean_pd=expected/len(y), oe=sum(y)/expected if expected else None)


def metrics(y, p, fraction=0.01):
    from sklearn.metrics import average_precision_score, roc_auc_score, roc_curve
    require(0 < fraction <= 1, "Review fraction must lie in (0,1]")
    require(len(y) == len(p) > 0 and set(y) <= {0, 1}, "Invalid labels or lengths")
    require(all(0 <= x <= 1 for x in p), "PD must be a probability")
    result = summary(y, p)
    result["brier"] = math.fsum((a-b)**2 for a, b in zip(y, p))/len(y)
    result.update(auc=None, ks=None, average_precision=None)
    if len(set(y)) == 2:
        fpr, tpr, _ = roc_curve(y, p, drop_intermediate=False)
        result.update(auc=float(roc_auc_score(y, p)), ks=float(max(abs(tpr-fpr))),
                      average_precision=float(average_precision_score(y, p)))
    k = math.ceil(len(y)*fraction)
    threshold = sorted(p, reverse=True)[k-1]
    tied = [a for a, b in zip(y, p) if b == threshold]
    above = [a for a, b in zip(y, p) if b > threshold]
    hits = sum(above) + (k-len(above))*sum(tied)/len(tied)
    result["review"] = dict(k=k, threshold=threshold, ties=len(tied),
                            expected_precision=hits/k, expected_recall=hits/sum(y) if sum(y) else None)
    bands = defaultdict(list)
    for a, b in zip(y, p):
        label = next(s for cap, s in [(0.02, "<2%"), (0.05, "2-<5%"), (0.10, "5-<10%"),
                                      (0.20, "10-<20%"), (2, "20%+")] if b < cap)
        bands[label].append((a, b))
    result["bands"] = {s: summary(*zip(*pairs)) for s, pairs in bands.items()}
    return result


FEATURES = ["dpd", "utilization", "missed_6m", "score_drop_6m"]


def split(rows, cutoff, validation, oot):
    require(validation < oot <= cutoff, "Invalid split dates")
    parts = {"train": [], "validation": [], "oot": []}
    exclusions, seen = Counter(), set()
    for r in rows:
        uid = r["loan_id"]
        require(uid and uid not in seen, "Expected one snapshot per independent loan")
        seen.add(uid)
        d = day(r["as_of"])
        require(d <= cutoff, "Snapshot after data cutoff")
        if d < validation:
            name, boundary = "train", validation
        elif d < oot:
            name, boundary = "validation", oot
        else:
            name, boundary = "oot", None
        end = anniversary(d)
        if end > cutoff or (boundary and end >= boundary):
            exclusions[name + "_incomplete_or_overlap"] += 1
            continue
        require(day(r["features_available"]) <= d, "Feature leakage after as_of")
        dpd = int(r["dpd"])
        require(dpd >= 0, "Negative DPD")
        if dpd >= 90:
            exclusions[name + "_already_90plus"] += 1
            continue
        x = [float(r[f]) for f in FEATURES]
        require(all(map(math.isfinite, x)) and x[1] >= 0 and x[2] >= 0 and x[2].is_integer(),
                "Invalid behavioural feature")
        require(r["default_12m"] in ("0", "1"), "Missing or invalid mature default_12m")
        parts[name].append((x, int(r["default_12m"])))
    return parts, dict(exclusions)


def model(rows, cutoff, validation, oot, fraction=0.01):
    from sklearn.ensemble import GradientBoostingClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    import sklearn
    parts, excluded = split(rows, cutoff, validation, oot)
    for name, records in parts.items():
        require(records, "No eligible rows in " + name)
        if name != "oot":
            require(len(set(y for _, y in records)) == 2, "Need both classes in " + name)
    x, y = zip(*parts["train"])
    vx, vy = zip(*parts["validation"])
    candidates = {
        "logistic": make_pipeline(StandardScaler(), LogisticRegression(solver="lbfgs", max_iter=1000)),
        "boosting": GradientBoostingClassifier(n_estimators=60, learning_rate=.05,
                                                max_depth=2, min_samples_leaf=20, random_state=17)
    }
    results = {}
    for name, estimator in candidates.items():
        estimator.fit(x, y)
        results[name] = metrics(vy, estimator.predict_proba(vx)[:, 1].tolist(), fraction)
    winner = min(candidates, key=lambda key: results[key]["brier"])
    tx, ty = zip(*parts["oot"])
    score = candidates[winner].predict_proba(tx)[:, 1].tolist()
    lr = candidates["logistic"].steps[-1][1]
    return dict(features=FEATURES, standardized_logit=dict(zip(FEATURES, lr.coef_[0].tolist())),
                cutoff=str(cutoff), validation_start=str(validation), oot_start=str(oot),
                sklearn=sklearn.__version__, excluded=excluded, train=dict(n=len(y), bad=sum(y)),
                validation=results, selected_by_validation_brier=winner,
                oot=metrics(ty, score, fraction))


def demo_fpd():
    for cohort, good_n, due in [("2024-01", 7500, "2024-01-10"), ("2024-02", 5500, "2024-02-10")]:
        for group, n, rate in [("returning", good_n, 10), ("new", 10000-good_n, 50)]:
            for i in range(n):
                bad = i < n * (rate + (2 if cohort == "2024-02" else 0)) // 1000
                yield dict(loan_id=cohort+group+str(i), cohort=cohort, first_due=due,
                           segment=group, fpd7=str(int(bad)))
    yield dict(loan_id="late", cohort="2024-02", first_due="2024-02-29", segment="new", fpd7="")


def demo_pd():
    rng = random.Random(17)
    for year, n in [(2020, 4000), (2022, 2000), (2024, 2000)]:
        d = "%d-06-30" % year
        for i in range(n):
            dpd = rng.randrange(1, 70) if rng.random() < .25 else 0
            util, missed, drop = rng.random()*1.2, rng.randrange(4), round(rng.gauss(0, 25))
            z = -4.9 + .038*dpd + 1.55*util + .39*missed + .014*drop + .08*(year-2020)
            yield dict(loan_id=d+str(i), as_of=d, features_available=d, dpd=dpd,
                       utilization=util, missed_6m=missed, score_drop_6m=drop,
                       default_12m=str(int(rng.random() < 1/(1+math.exp(-z)))))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode")
    sub.add_parser("demo", help="Run all synthetic workflows")
    example = sub.add_parser("examples", help="Write synthetic CSVs to a new directory")
    example.add_argument("directory", type=Path)
    app = sub.add_parser("decisions", help="Audit decline reasons, score coverage and policy migration")
    source = app.add_mutually_exclusive_group(required=True)
    source.add_argument("--demo", action="store_true")
    source.add_argument("--csv", type=Path)
    app.add_argument("--cutoff", type=day)
    app.add_argument("--order", help="Baseline reason codes, highest priority first, comma-separated")
    app.add_argument("--compare-order", help="Permutation of baseline codes")
    app.add_argument("--market")
    app.add_argument("--product")
    for mode in ("fpd", "model"):
        cmd = sub.add_parser(mode)
        cmd.add_argument("csv", type=Path)
        cmd.add_argument("--cutoff", type=day, required=True)
        if mode == "fpd":
            cmd.add_argument("--cohorts", nargs=2, required=True)
        else:
            cmd.add_argument("--validation", type=day, required=True)
            cmd.add_argument("--oot", type=day, required=True)
            cmd.add_argument("--review", type=float, default=.01)
    args = parser.parse_args()
    try:
        if args.mode == "examples":
            args.directory.mkdir()
            for filename, rows in [("loans.csv", demo_fpd()), ("snapshots.csv", demo_pd()),
                                   ("applications.csv", decisions.demo_rows())]:
                first = next(rows)
                with (args.directory / filename).open("x", encoding="utf-8", newline="") as stream:
                    writer = csv.DictWriter(stream, fieldnames=list(first))
                    writer.writeheader()
                    writer.writerow(first)
                    writer.writerows(rows)
            output = dict(synthetic=True, directory=str(args.directory))
        elif args.mode == "demo":
            output = dict(synthetic=True,
                          decisions=decisions.demo(),
                          fpd=fpd(demo_fpd(), day("2024-03-01"), "2024-01", "2024-02"),
                          pd=model(demo_pd(), day("2025-12-31"), day("2022-01-01"), day("2024-01-01")))
        elif args.mode == "decisions":
            if args.demo:
                require(args.order is None and args.cutoff is None, "Demo uses fixed baseline and cutoff")
                output = decisions.demo(args.compare_order, args.market, args.product)
            else:
                require(args.cutoff and args.order, "Supply --cutoff and --order for CSV")
                output = decisions.analyze(read(args.csv), args.cutoff, args.order,
                                           args.compare_order, args.market, args.product)
        elif args.mode == "fpd":
            output = fpd(read(args.csv), args.cutoff, *args.cohorts)
        elif args.mode == "model":
            output = model(read(args.csv), args.cutoff, args.validation, args.oot, args.review)
        else:
            parser.error("Choose demo, examples, decisions, fpd or model")
        print(json.dumps(output, allow_nan=False, indent=2, ensure_ascii=False))
    except (ValueError, KeyError, OSError, ImportError, csv.Error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
