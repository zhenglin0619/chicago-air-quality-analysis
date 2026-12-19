"""Validate collection scope, offline replay, and winter data quality."""

import sqlite3
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path

import pandas as pd

from chicago_air_quality.collection.winter import collect, validate_scope
from chicago_air_quality.completeness import analyze
from chicago_air_quality.database import load
from chicago_air_quality.quality import clean
from chicago_air_quality.verification.cleaning import verify


class ThreeMonthScopeTests(unittest.TestCase):
    def test_calendar_windows_including_leap_year(self):
        for start, end in [('2025-12-01', '2026-02-28'), ('2026-05-01', '2026-07-31'),
                           ('2023-12-01', '2024-02-29')]:
            validate_scope(start, end, [2933, 2070, 2934, 3277, 2087664])

    def test_partial_month_and_two_year_ranges_rejected(self):
        for start, end in [('2025-12-02', '2026-02-28'), ('2025-12-01', '2026-03-01'),
                           ('2024-11-01', '2026-10-31'), ('2026-01-01', '2026-01-07')]:
            with self.assertRaises(ValueError):
                validate_scope(start, end, [2933])

    def test_duplicate_empty_and_excess_sensors_rejected(self):
        for sensors in [[], [2933, 2933], [0], list(range(1, 7))]:
            with self.assertRaises(ValueError):
                validate_scope('2025-12-01', '2026-02-28', sensors)

    def test_replay_regenerates_completeness_input(self):
        """Verify that offline replay regenerates the completeness export."""
        snapshot = (
            Path(__file__).resolve().parents[1]
            / 'data/samples/2025-12-01_2026-02-28'
        )
        sensors = [2933, 2070, 2934, 3277, 2087664]
        start, end = '2025-12-01', '2026-02-28'

        with tempfile.TemporaryDirectory() as tmp:
            output = collect(
                Namespace(
                    start=start,
                    end=end,
                    sensors=sensors,
                    replay=snapshot,
                    output_dir=Path(tmp) / 'replay',
                )
            )

            rows = pd.read_csv(output / 'daily_measurements.csv')
            self.assertEqual(len(rows), 450)

            for threshold, expected in [(75, 100.0), (100, 95.1)]:
                with self.subTest(threshold=threshold):
                    _, windows, _ = analyze(
                        rows.copy(), sensors, start, end, threshold
                    )
                    self.assertEqual(
                        windows['average_pct'].tolist(), [expected]
                    )

    def test_committed_three_month_snapshot_end_to_end(self):
        snapshot = Path(__file__).resolve().parents[1] / 'data/samples/2025-12-01_2026-02-28'
        sensors = [2933, 2070, 2934, 3277, 2087664]
        with tempfile.TemporaryDirectory() as temporary:
            database = Path(temporary) / 'winter.sqlite3'
            loaded = load(snapshot / 'daily_pm25.csv', snapshot / 'selected_stations.csv', database,
                          sensors, '2025-12-01', '2026-02-28', 'committed winter fixture')
            self.assertEqual(loaded['inserted_rows'], 450)
            for threshold, expected in [(75, 450), (100, 428)]:
                result = clean(database, snapshot, sensors, '2025-12-01', '2026-02-28', threshold)
                self.assertEqual(result['status_counts']['accepted'], expected)
                self.assertEqual(result['sql_python_matches'], 450)
                self.assertEqual(result['raw_records_cross_checked'], 450)
                self.assertTrue(all(s['dates_present'] == 90 and not s['missing_dates'] for s in result['sensors']))
                with sqlite3.connect(database) as connection:
                    verify(connection, snapshot, result['run_id'])
                self.assertTrue(clean(database, snapshot, sensors, '2025-12-01', '2026-02-28', threshold)['repeat_run'])
            with sqlite3.connect(database) as connection:
                self.assertEqual(connection.execute('SELECT count(*) FROM daily_measurements').fetchone()[0], 450)


if __name__ == '__main__':
    unittest.main()
