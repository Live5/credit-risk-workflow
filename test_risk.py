import csv
import tempfile
import unittest
from pathlib import Path
from risk import day, demo_fpd, demo_pd, fpd, metrics, model, read, split, anniversary


class Portfolio(unittest.TestCase):
    def setUp(self):
        self.a = dict(loan_id="a", first_due="2024-02-22", cohort="a", segment="X", fpd7="1")
        self.b = dict(self.a, loan_id="b", cohort="b", fpd7="0")

    def calc(self, rows):
        return fpd(rows, day("2024-02-29"), "a", "b")

    def test_known_change(self):
        r = fpd(demo_fpd(), day("2024-03-01"), "2024-01", "2024-02")
        self.assertEqual(r["excluded"], {"2024-02_immature": 1})
        self.assertAlmostEqual(r["delta_pp"], 1)
        self.assertAlmostEqual(r["decomposition"]["within_pp"], .2)
        self.assertAlmostEqual(r["decomposition"]["mix_pp"], .8)
        self.assertAlmostEqual(r["decomposition"]["new_rate_at_old_mix"], .022)

    def test_boundary(self):
        r = self.calc([self.a, dict(self.b, first_due="2024-02-23", fpd7="")])
        self.assertEqual(r["cohorts"]["a"]["rate"], 1)
        self.assertIsNone(r["cohorts"]["b"]["rate"])
        self.assertIsNone(r["decomposition"])

    def test_duplicates_and_missing(self):
        for row in (self.a, dict(self.b, fpd7="")):
            with self.assertRaises(ValueError):
                self.calc([self.a, row])

    def test_new_segment(self):
        r = self.calc([self.a, dict(self.b, segment="Y")])
        self.assertIsNone(r["decomposition"])
        self.assertEqual(r["delta_pp"], -100)

    def test_csv(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "loans.csv"
            with path.open("w", newline="", encoding="utf-8-sig") as stream:
                writer = csv.DictWriter(stream, fieldnames=list(self.a))
                writer.writeheader()
                writer.writerows([self.a, self.b])
            self.assertEqual(self.calc(read(path)), self.calc([self.a, self.b]))


class Modelling(unittest.TestCase):
    dates = (day("2025-12-31"), day("2022-01-01"), day("2024-01-01"))

    def test_windows(self):
        self.assertEqual(str(anniversary(day("2024-02-29"))), "2025-02-28")
        a = next(demo_pd())
        parts, e = split([a, dict(a, as_of="2021-01-01", loan_id="b"),
                          dict(a, as_of="2025-01-01", loan_id="c", default_12m=""),
                          dict(a, dpd=90, loan_id="d")], *self.dates)
        self.assertEqual(len(parts["train"]), 1)
        self.assertEqual(sum(e.values()), 3)

    def test_data_quality(self):
        a = next(demo_pd())
        for row in [dict(a, features_available="2020-07-01"), dict(a, utilization="nan"),
                    dict(a, default_12m=""), dict(a, dpd=-1)]:
            with self.assertRaises(ValueError):
                split([row], *self.dates)
        with self.assertRaises(ValueError):
            split([a, a], *self.dates)

    def test_metrics(self):
        r = metrics([0, 0, 1, 1], [.1, .2, .8, .9])
        self.assertAlmostEqual(r["brier"], .025)
        self.assertAlmostEqual(r["oe"], 1)
        self.assertEqual((r["auc"], r["ks"]), (1, 1))
        self.assertAlmostEqual(metrics([0, 1], [.5, .5])["review"]["expected_precision"], .5)
        self.assertIsNone(metrics([0, 0], [0, 0])["auc"])
        self.assertIsNone(metrics([0, 0], [0, 0])["oe"])

    def test_holdout_cannot_select(self):
        rows = list(demo_pd())
        r = model(rows, *self.dates)
        for row in rows:
            if row["as_of"] >= "2024-01-01":
                row["default_12m"] = "0"
        s = model(rows, *self.dates)
        self.assertEqual(r["selected_by_validation_brier"], s["selected_by_validation_brier"])
        self.assertAlmostEqual(r["oot"]["mean_pd"], s["oot"]["mean_pd"])
        self.assertEqual(s["oot"]["bad"], 0)
        self.assertGreater(r["oot"]["bad"], 0)
        self.assertEqual(r["oot"]["review"]["k"], 20)
        self.assertEqual(sum(x["n"] for x in r["oot"]["bands"].values()), 2000)


if __name__ == "__main__":
    unittest.main()
