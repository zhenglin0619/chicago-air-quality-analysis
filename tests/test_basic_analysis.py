"""Integration and deliberate-corruption checks for the winter analysis."""

import csv
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

from chicago_air_quality.analysis import run
from chicago_air_quality.quality import clean
from chicago_air_quality.database import load
from chicago_air_quality.verification.analysis import verify_exports, average_ranks
from chicago_air_quality.station_comparison import correlations
import pandas as pd


class BasicAnalysisTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temp.name)
        cls.snapshot = Path(__file__).resolve().parents[1] / 'data/samples/2025-12-01_2026-02-28'
        cls.db = cls.root / 'winter.sqlite3'
        sensors = [2933, 2070, 2934, 3277, 2087664]
        load(cls.snapshot / 'daily_pm25.csv', cls.snapshot / 'selected_stations.csv', cls.db,
             sensors, '2025-12-01', '2026-02-28', 'analysis test')
        cls.primary = clean(cls.db, cls.snapshot, sensors, '2025-12-01', '2026-02-28', 75)['run_id']
        cls.strict = clean(cls.db, cls.snapshot, sensors, '2025-12-01', '2026-02-28', 100)['run_id']
        cls.output = cls.root / 'analysis'
        cls.report = run(cls.db, cls.snapshot, None, cls.output)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_real_snapshot_uses_only_one_run_and_checks_all_groups(self):
        self.assertEqual(self.report['daily_rows_matched'], 450)
        self.assertEqual(self.report['summary_groups_matched'], 20)
        self.assertEqual(self.report['aligned_dates_matched'], 90)
        self.assertEqual(self.report['raw_records_rechecked'], 450)
        self.assertTrue(self.report['database_and_snapshot_unchanged'])
        self.assertEqual(sorted(p.stem for p in self.output.glob('*.png')),
                         ['daily_heatmap', 'daily_timeseries', 'monthly_means', 'selected_dates',
                          'station_correlations', 'station_distribution', 'station_map'])
        self.assertEqual(self.report['comparison_checks']['correlation_coefficients_matched'], 30)

    def test_strict_policy_is_not_silently_substituted(self):
        target = self.root / 'wrong-policy'
        with self.assertRaisesRegex(ValueError, '75%'):
            run(self.db, self.snapshot, self.strict, target)
        self.assertFalse(target.exists())

    def test_existing_outputs_are_preserved(self):
        before = (self.output / 'station_summary.csv').read_bytes()
        with self.assertRaisesRegex(ValueError, 'already exists'):
            run(self.db, self.snapshot, self.primary, self.output)
        self.assertEqual(before, (self.output / 'station_summary.csv').read_bytes())

    def test_independent_verifier_detects_wrong_mean_and_duplicate(self):
        for failure in ('mean', 'duplicate'):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as temporary:
                directory = Path(temporary)
                for source in self.output.glob('*.csv'):
                    shutil.copyfile(source, directory / source.name)
                path = directory / ('station_summary.csv' if failure == 'mean' else 'daily_values.csv')
                with path.open(encoding='utf-8-sig', newline='') as stream:
                    reader = csv.DictReader(stream)
                    fields, rows = reader.fieldnames, list(reader)
                if failure == 'mean':
                    rows[0]['mean_pm25'] = str(float(rows[0]['mean_pm25'])+0.1)
                else:
                    rows.append(dict(rows[0]))
                with path.open('w', encoding='utf-8-sig', newline='') as stream:
                    writer = csv.DictWriter(stream, fieldnames=fields)
                    writer.writeheader()
                    writer.writerows(rows)
                with sqlite3.connect(self.db.resolve().as_uri()+'?mode=ro', uri=True) as conn:
                    with self.assertRaises(ValueError):
                        verify_exports(conn, self.snapshot, self.primary, directory)

    def test_pair_alignment_coefficient_and_baseline_corruption_are_rejected(self):
        for filename, field in [('paired_daily.csv','value_b'), ('correlations.csv','pearson_levels'),
                                ('event_comparison.csv','baseline_median')]:
            with self.subTest(filename=filename), tempfile.TemporaryDirectory() as temporary:
                directory = Path(temporary)
                for source in self.output.glob('*.csv'):
                    shutil.copyfile(source, directory / source.name)
                path = directory / filename
                with path.open(encoding='utf-8-sig', newline='') as stream:
                    reader = csv.DictReader(stream)
                    fields, rows = reader.fieldnames, list(reader)
                rows[0][field] = str(float(rows[0][field])+.1)
                with path.open('w', encoding='utf-8-sig', newline='') as stream:
                    writer = csv.DictWriter(stream, fieldnames=fields)
                    writer.writeheader()
                    writer.writerows(rows)
                with sqlite3.connect(self.db.resolve().as_uri()+'?mode=ro', uri=True) as conn:
                    with self.assertRaises(ValueError):
                        verify_exports(conn,self.snapshot,self.primary,directory)

    def test_ties_and_constant_series(self):
        self.assertEqual(average_ranks([4,1,1,3]), [4,1.5,1.5,3])
        pairs = pd.DataFrame({'sensor_a':[1,1,1], 'sensor_b':[2,2,2],
                              'station_a':['a']*3, 'station_b':['b']*3,
                              'date_local':['2026-01-01','2026-01-02','2026-01-03'],
                              'value_a':[2,2,2], 'value_b':[1,2,4],
                              'change_a':[None,0,0], 'change_b':[None,1,2]})
        with self.assertRaisesRegex(ValueError,'nonconstant'):
            correlations(pairs)


if __name__ == '__main__':
    unittest.main()
