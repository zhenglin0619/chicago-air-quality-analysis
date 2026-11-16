"""Offline database checks. Mutations below are synthetic test cases, not observations."""

import csv
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from load_database import load


FIXTURE = Path(__file__).parent / 'fixtures' / 'database'


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.measurements = self.root / 'daily.csv'
        self.metadata = self.root / 'metadata.csv'
        self.database = self.root / 'test.sqlite3'
        self.measurements.write_bytes((FIXTURE / 'daily_pm25.csv').read_bytes())
        self.metadata.write_bytes((FIXTURE / 'selected_stations.csv').read_bytes())

    def run_load(self):
        return load(self.measurements, self.metadata, self.database,
                    [2933, 2934, 12023512], '2026-11-01', '2026-11-07', 'offline test fixture')

    def edit(self, fn, path=None):
        path = path or self.measurements
        with path.open(encoding='utf-8', newline='') as f:
            reader = csv.DictReader(f)
            fields, rows = reader.fieldnames, list(reader)
        fn(rows)
        with path.open('w', encoding='utf-8', newline='') as f:
            writer = csv.DictWriter(f, fields)
            writer.writeheader()
            writer.writerows(rows)

    def query(self, sql):
        with sqlite3.connect(self.database) as conn:
            return conn.execute(sql).fetchall()

    def test_real_sample_round_trip_and_repeat(self):
        first = self.run_load()
        second = self.run_load()
        self.assertEqual(first['inserted_rows'], 21)
        self.assertEqual(second['inserted_rows'], 0)
        self.assertEqual(second['unchanged_rows'], 21)
        self.assertEqual(second['totals'], {'locations': 3, 'sensors': 3,
                                          'daily_measurements': 21, 'import_batches': 1})
        self.assertEqual(sum(len(s['review']) for s in second['sensors']), 4)
        self.assertEqual(first['round_trip_verified_rows'], 21)
        self.assertTrue(all(s['database_dates'] == 7 for s in second['sensors']))
        with self.measurements.open(encoding='utf-8', newline='') as stream:
            original = list(csv.DictReader(stream))
        stored = self.query('SELECT source_row_json FROM daily_measurements ORDER BY source_row_number')
        self.assertEqual([json.loads(row[0]) for row in stored], original)

    def test_null_zero_negative_and_flags_are_preserved(self):
        def mutate(rows):
            rows[0]['pm25'] = ''
            rows[1]['pm25'] = '0'
            rows[2]['pm25'] = '-1.2'
            rows[2]['has_flags'] = 'True'
        self.edit(mutate)
        self.run_load()
        values = self.query('SELECT pm25, has_flags, review_reasons_json FROM daily_measurements ORDER BY source_row_number')
        self.assertIsNone(values[0][0])
        self.assertEqual(values[1][0], 0)
        self.assertEqual(values[2][0], -1.2)
        self.assertEqual(values[2][1], 1)
        self.assertIn('missing_pm25', values[0][2])
        self.assertIn('negative_pm25', values[2][2])

    def test_duplicate_input_rejected_without_database(self):
        self.edit(lambda rows: rows.append(dict(rows[0])))
        with self.assertRaisesRegex(ValueError, 'Duplicate sensor/date'):
            self.run_load()
        self.assertFalse(self.database.exists())

    def test_conflicting_input_duplicate_rejected(self):
        self.edit(lambda rows: rows.append({**rows[0], 'pm25': '999'}))
        with self.assertRaisesRegex(ValueError, 'Duplicate sensor/date'):
            self.run_load()

    def test_changed_existing_value_rolls_back_whole_batch(self):
        # Seed all but the first row so the second import inserts before finding a conflict.
        original = self.measurements.read_bytes()
        self.edit(lambda rows: rows.pop(0))
        self.run_load()
        self.measurements.write_bytes(original)
        self.edit(lambda rows: rows[-1].update(pm25='999'))
        with self.assertRaisesRegex(ValueError, 'no automatic overwrite'):
            self.run_load()
        self.assertEqual(self.query('SELECT count(*) FROM daily_measurements'), [(20,)])
        self.assertEqual(self.query('SELECT count(*) FROM import_batches'), [(1,)])
        self.assertEqual(self.query("SELECT count(*) FROM daily_measurements WHERE sensor_id=2933 AND date_local='2026-11-01'"), [(0,)])

    def test_entire_missing_sensor_and_missing_date_reported(self):
        self.edit(lambda rows: rows.__setitem__(slice(None),
                  [r for r in rows if r['sensor_id'] != '12023512' and r['date_local'] != '2026-11-03']))
        report = self.run_load()
        missing = {s['sensor_id']: s for s in report['sensors']}
        self.assertEqual(len(missing[12023512]['database_missing_dates']), 7)
        self.assertEqual(missing[2933]['input_missing_dates'], ['2026-11-03'])
        self.assertIsNone(missing[12023512]['first_date'])

    def test_header_only_csv_reports_all_days_missing(self):
        self.edit(lambda rows: rows.clear())
        report = self.run_load()
        self.assertEqual(report['input_rows'], 0)
        self.assertTrue(all(len(s['database_missing_dates']) == 7 for s in report['sensors']))

    def test_invalid_structure_rejected(self):
        original = self.measurements.read_bytes()
        for update in ({'unit': 'ppm'}, {'location_id': '999'}, {'date_local': '2026-02-30'},
                       {'date_local': '2026-11-08'}, {'sensor_id': '999'}, {'pm25': 'nan'},
                       {'has_flags': 'maybe'}, {'period_from_utc': '2026-11-01T00:00:00Z'},
                       {'period_from_utc': '2026-11-01T05:00:00'}):
            with self.subTest(update=update):
                self.measurements.write_bytes(original)
                self.edit(lambda rows: rows[0].update(update))
                with self.assertRaises(ValueError):
                    self.run_load()
        self.assertFalse(self.database.exists())

    def test_missing_metadata_rejected(self):
        self.edit(lambda rows: rows.pop(), self.metadata)
        with self.assertRaisesRegex(ValueError, 'Missing metadata'):
            self.run_load()

    def test_changed_metadata_is_not_overwritten(self):
        self.run_load()
        self.edit(lambda rows: rows[0].update(latitude='40'), self.metadata)
        with self.assertRaisesRegex(ValueError, 'Existing location'):
            self.run_load()
        self.assertEqual(self.query('SELECT latitude FROM locations WHERE location_id=424'), [(41.7547,)])

    def test_foreign_key_and_unique_constraints(self):
        self.run_load()
        with sqlite3.connect(self.database) as conn:
            conn.execute('PRAGMA foreign_keys=ON')
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute('UPDATE daily_measurements SET sensor_id=999 WHERE sensor_id=2933')
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute('INSERT INTO daily_measurements SELECT * FROM daily_measurements LIMIT 1')

    def test_develop_exporter_format(self):
        # Adapt real observations to the existing exporter's column layout.
        with self.measurements.open(encoding='utf-8', newline='') as stream:
            rows = list(csv.DictReader(stream))
        mapping = {'sensor_id': 'sensor_id', 'date': 'date_local', 'value': 'pm25',
                   'datetime_from_utc': 'period_from_utc', 'observed_hours': 'coverage_observedCount',
                   'expected_hours': 'coverage_expectedCount', 'percent_coverage': 'coverage_percentCoverage',
                   'has_flags': 'has_flags'}
        with self.measurements.open('w', encoding='utf-8', newline='') as stream:
            writer = csv.DictWriter(stream, list(mapping))
            writer.writeheader()
            writer.writerows({key: row[source] for key, source in mapping.items()} for row in rows)
        report = self.run_load()
        self.assertEqual(report['inserted_rows'], 21)
        self.assertEqual(report['units'], ['µg/m³'])
        self.assertEqual(self.query('SELECT pm25 FROM daily_measurements WHERE sensor_id=2933 ORDER BY date_local LIMIT 1'), [(11.2,)])


if __name__ == '__main__':
    unittest.main()
