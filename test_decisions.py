"""Regression tests for aggregate application diagnostics."""
import csv
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import decisions
from risk import day, read


class Decisions(unittest.TestCase):
    cutoff = day('2026-06-30')

    def setUp(self):
        self.a = dict(application_id='sensitive-key', market='MX', product='trade',
                      decision='declined', reasons='B|A|A', as_of='2026-06-30',
                      owner_score='100', business_score='', candidate_decision='approved')
        self.b = dict(self.a, application_id='two', decision='approved', reasons='',
                      business_score='0', owner_score='40', candidate_decision='declined')

    def report(self, rows, **kwargs):
        return decisions.analyze(rows, self.cutoff, 'A,B', 'B,A', **kwargs)

    def test_labels_and_switches(self):
        result = self.report([self.a, self.b])
        self.assertNotIn('sensitive-key', json.dumps(result))
        r = result['overall']
        self.assertEqual(r['multi_hit'], 1)
        self.assertEqual(r['reassigned'], 1)
        self.assertEqual(r['moves'], [dict(before='A', after='B', n=1)])
        self.assertEqual(r['reasons']['A'], dict(hits=1, exclusive=0, primary=1,
                         reordered_primary=0, share_of_declines=1, incidence=.5))
        self.assertEqual(r['replay']['changed'], 2)
        self.assertEqual(r['replay']['decline_change_pp'], 0)

    def test_missing_and_boundaries(self):
        c = dict(self.a, application_id='three', business_score='70', owner_score='39.9')
        r = self.report([self.a, self.b, c])['overall']
        self.assertEqual(r['business']['mean'], 35)
        self.assertEqual(r['business']['missing'], 1)
        self.assertEqual(r['business']['coverage'], 2/3)
        self.assertEqual(sorted(r['owner']['bands'].values()), [1, 1, 1])
        self.assertIsNone(self.report([self.a])['overall']['business']['mean'])

    def test_no_candidate_no_declines(self):
        del self.b['candidate_decision']
        r = self.report([self.b])['overall']
        self.assertIsNone(r['replay'])
        self.assertEqual(r['decline_rate'], 0)
        self.assertIsNone(r['reasons']['A']['share_of_declines'])
        self.assertEqual(r['reasons']['A']['incidence'], 0)

    def test_filters_and_nonfinal_decisions(self):
        rows = [dict(self.b, application_id=x, decision=x, candidate_decision='')
                for x in ('withdrawn', 'pending', 'referred')]
        rows.extend([dict(self.a, as_of='2026-07-01'), dict(self.b, product='line')])
        r = self.report(rows, market='MX', product='trade')
        self.assertEqual(r['excluded'], dict(withdrawn=1, pending=1, referred=1,
                                             after_cutoff=1, outside_filter=1))
        self.assertEqual(r['segments'], [])
        self.assertIsNone(r['overall']['decline_rate'])
        self.assertIn('warning', r)

    def test_invalid_input(self):
        for patch in [dict(reasons='C'), dict(reasons=''), dict(reasons='A|'),
                      dict(application_id=''), dict(decision='approved'), dict(market=''),
                      dict(decision='review'), dict(business_score='NaN'), dict(owner_score='101'),
                      dict(candidate_decision=''), dict(as_of='2026-02-29')]:
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                self.report([dict(self.a, **patch)])
        for rows in [[], [self.a, self.a]]:
            with self.assertRaises(ValueError):
                self.report(rows)
        for order in ['A,A', 'A', 'A,B,C', 'A,B,']:
            with self.assertRaises(ValueError):
                decisions.analyze([self.a], self.cutoff, 'A,B', order)

    def test_reorder_invariants(self):
        root = decisions.demo()
        self.assertEqual(len(root['segments']), 9)
        r = root['overall']
        self.assertEqual((r['n'], r['declined'], r['multi_hit'], r['reassigned']), (900, 436, 88, 64))
        self.assertEqual(r['replay']['cells'], dict(pass_pass=417, pass_decline=47,
                                                    decline_pass=42, decline_decline=394))
        old = decisions.demo(','.join(decisions.DEMO_ORDER))['overall']
        self.assertEqual(old['reassigned'], 0)
        self.assertEqual(old['replay'], r['replay'])
        for key in ('n', 'declined', 'multi_hit', 'reassigned'):
            self.assertEqual(sum(x[key] for x in root['segments']), r[key])
        for group in root['segments'] + [r]:
            for key in ('primary', 'reordered_primary'):
                self.assertEqual(sum(x[key] for x in group['reasons'].values()), group['declined'])

    def test_mexico_approval_direction(self):
        r = decisions.demo(market='MX')['overall']
        self.assertEqual((r['n'], r['declined'], r['reassigned']), (300, 164, 30))
        self.assertEqual(r['business']['coverage'], .81)
        replay = r['replay']
        self.assertEqual(replay['changed'], 35)
        self.assertAlmostEqual(replay['approval_change_pp'], 100 * 5 / 300)
        self.assertAlmostEqual(replay['candidate_approval_rate'], .47)
        self.assertAlmostEqual(replay['decline_change_pp'], -replay['approval_change_pp'])

    def test_documented_example(self):
        doc = Path(__file__).with_name('workflow.md').read_text(encoding='utf-8')
        data = doc.split('## Application decisions')[1].split('```csv\n')[1].split('```')[0]
        rows = csv.DictReader(io.StringIO(data))
        r = decisions.analyze(rows, self.cutoff, 'NO_FILE,BUSINESS,OWNER',
                              'OWNER,NO_FILE,BUSINESS')['overall']
        self.assertEqual((r['n'], r['declined'], r['reassigned'], r['replay']['changed']), (3, 2, 1, 2))

    def test_cli_from_csv(self):
        cli = [sys.executable, '-B', str(Path(__file__).with_name('risk.py').resolve())]
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / 'samples'
            subprocess.check_output(cli + ['examples', str(folder)], cwd=tmp)
            path = str(folder / 'applications.csv')
            self.assertEqual(len(list(read(path))), 900)
            args = ['decisions', '--csv', path, '--order', ','.join(decisions.DEMO_ORDER),
                    '--cutoff', str(self.cutoff), '--market', 'MX', '--product', 'trade',
                    '--compare-order', 'OWNER,VERIFY,HISTORY,NO_FILE,BUSINESS']
            r = json.loads(subprocess.check_output(cli + args, cwd=tmp))
            expected = decisions.demo(market='MX', product='trade')
            del expected['synthetic']
            self.assertEqual(r, expected)
