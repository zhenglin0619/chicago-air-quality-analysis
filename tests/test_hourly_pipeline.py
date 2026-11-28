"""Offline hourly regressions; hourly observations below are synthetic test data."""

import csv
import importlib.util
import io
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from datetime import date
from pathlib import Path
from unittest.mock import Mock, patch

from chicago_air_quality.database import load as load_daily


ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = ROOT / 'data/samples/2025-12-01_2026-02-28'


def script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'scripts' / f'{name}.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


fetch = script('fetch_hourly_for_dashboard')
loader = script('load_hourly_database')
STATION = {'location_name': 'CHI_COM', 'timezone': 'America/Chicago'}


def observation(start='2026-02-15T06:00:00Z', end='2026-02-15T07:00:00Z'):
    return {
        'parameter': {'name': 'pm25', 'units': 'µg/m³'},
        'period': {'datetimeFrom': {'utc': start}, 'datetimeTo': {'utc': end}},
        'value': 12.5, 'flagInfo': {'hasFlags': False},
        'coverage': {'observedCount': 1, 'expectedCount': 1, 'percentCoverage': 100},
    }


def as_csv(rows):
    stream = io.StringIO(newline='')
    writer = csv.DictWriter(stream, fetch.FIELDS)
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode('utf-8')


def parsed(raw=None):
    return fetch.parse_hour(raw if raw is not None else observation(), 2933, STATION)


class HourlyParsingTests(unittest.TestCase):
    def test_installed_dependencies_allow_both_cli_help_commands(self):
        for name in ('fetch_hourly_for_dashboard', 'load_hourly_database'):
            with self.subTest(script=name):
                result = subprocess.run(
                    [sys.executable, str(ROOT / 'scripts' / f'{name}.py'), '--help'],
                    capture_output=True, text=True,
                )
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_interval_start_determines_local_date_and_hour(self):
        row = parsed(observation('2026-02-01T05:00:00Z', '2026-02-01T06:00:00Z'))
        self.assertEqual((row['date_local'], row['hour_local']), ('2026-01-31', 23))
        self.assertEqual(loader.parse_source(as_csv([row]))[0][3:5], ('2026-01-31', 23))

    def test_dst_repeated_local_hour_keeps_distinct_utc_keys(self):
        rows = [parsed(observation('2026-11-01T06:00:00Z', '2026-11-01T07:00:00Z')),
                parsed(observation('2026-11-01T07:00:00Z', '2026-11-01T08:00:00Z'))]
        self.assertEqual([r['hour_local'] for r in rows], [1, 1])
        self.assertNotEqual(rows[0]['datetime_local'], rows[1]['datetime_local'])
        self.assertEqual(len(loader.parse_source(as_csv(rows))), 2)

    def test_coverage_decisions_are_independently_matched_on_import(self):
        cases = [
            ({}, 'valid'),
            ({'percentCoverage': 80}, 'valid'),  # Time coverage is not a count ratio.
            ({'percentCoverage': 75}, 'valid'),
            ({'percentCoverage': 74}, 'low_hour_coverage'),
            ({'percentCoverage': None}, 'unknown_hour_coverage'),
            ({'observedCount': None}, 'unknown_hour_coverage'),
            ({'expectedCount': None}, 'unknown_hour_coverage'),
            ({'observedCount': 0}, 'invalid_hour_coverage'),
            ({'observedCount': 0, 'percentCoverage': 0}, 'low_hour_coverage'),
            ({'expectedCount': 0}, 'invalid_hour_coverage'),
            ({'expectedCount': 0, 'observedCount': None}, 'invalid_hour_coverage'),
            ({'observedCount': -1}, 'invalid_hour_coverage'),
            ({'observedCount': 2}, 'invalid_hour_coverage'),
            ({'observedCount': .5}, 'invalid_hour_coverage'),
            ({'expectedCount': 1.5}, 'invalid_hour_coverage'),
            ({'percentCoverage': 101}, 'invalid_hour_coverage'),
            ({'percentCoverage': -1}, 'invalid_hour_coverage'),
        ]
        for update, status in cases:
            with self.subTest(coverage=update):
                raw = observation()
                raw['coverage'].update(update)
                row = parsed(raw)
                self.assertEqual(row['quality_status'], status)
                self.assertEqual(loader.parse_source(as_csv([row]))[0][11], status)

    def test_nonfinite_and_malformed_coverage_cannot_be_valid(self):
        for field in ('observedCount', 'expectedCount', 'percentCoverage'):
            for value in (float('nan'), float('inf'), 'not-a-number'):
                with self.subTest(field=field, value=value):
                    raw = observation()
                    raw['coverage'][field] = value
                    self.assertEqual(parsed(raw)['quality_status'], 'invalid_hour_coverage')

    def test_values_and_api_flags_remain_nonvalid(self):
        for value, flag, status in [(None, False, 'missing_value'),
                                     (-1, False, 'negative_value'),
                                     (12, True, 'api_flagged'),
                                     (12, None, 'unknown_flag')]:
            with self.subTest(value=value, flag=flag):
                raw = observation()
                raw['value'], raw['flagInfo']['hasFlags'] = value, flag
                row = parsed(raw)
                self.assertEqual(row['quality_status'], status)
                self.assertEqual(loader.parse_source(as_csv([row]))[0][11], status)

    def test_bad_units_and_incomplete_or_invalid_intervals_are_rejected(self):
        changes = [
            {'parameter': {'name': 'o3', 'units': 'µg/m³'}},
            {'parameter': {'name': 'pm25', 'units': 'ppm'}},
            {'period': {'datetimeFrom': {'utc': '2026-02-15T06:00:00Z'}}},
            {'period': {'datetimeFrom': {'utc': '2026-02-15T06:00:00Z'},
                        'datetimeTo': {'utc': '2026-02-15T07:00:00'}}},
            {'period': {'datetimeFrom': {'utc': '2026-02-15T06:00:00Z'},
                        'datetimeTo': {'utc': '2026-02-15T08:00:00Z'}}},
        ]
        for change in changes:
            with self.subTest(change=change):
                raw = observation()
                raw.update(change)
                with self.assertRaises(ValueError):
                    parsed(raw)

    def test_import_rejects_forged_quality_duplicate_hours_and_wrong_local_date(self):
        good = parsed()
        bad_coverage = {**good, 'observed_count': 0}  # Falsely labelled valid.
        for rows in ([bad_coverage], [good, good], [{**good, 'date_local': '2026-02-14'}],
                     [{**good, 'quality_status': 'unknown_coverage'}]):
            with self.subTest(rows=rows):
                with self.assertRaises(ValueError):
                    loader.parse_source(as_csv(rows))

    def test_month_chunks_include_requested_boundary_dates(self):
        self.assertEqual(list(fetch.month_windows(date(2025, 12, 30), date(2026, 2, 2))), [
            (date(2025, 12, 30), date(2025, 12, 31)),
            (date(2026, 1, 1), date(2026, 1, 31)),
            (date(2026, 2, 1), date(2026, 2, 2)),
        ])

    def test_later_sensor_failure_preserves_existing_csv(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            output = folder / 'hours.csv'
            output.write_bytes(b'previous successful output')
            metadata = {2933: STATION, 2070: {**STATION, 'location_name': 'ALSIP'}}
            with patch.object(fetch, 'sensors_metadata', return_value=metadata), \
                 patch.object(fetch, 'load_dotenv'), \
                 patch.dict(fetch.os.environ, {'OPENAQ_API_KEY': 'synthetic-test-key'}), \
                 patch.object(fetch.time, 'sleep'), \
                 patch.object(fetch, 'get_json', side_effect=[
                     {'results': [observation()]}, RuntimeError('simulated failure')]):
                with self.assertRaisesRegex(RuntimeError, 'simulated failure'):
                    fetch.collect([2933, 2070], date(2026, 2, 15), date(2026, 2, 15),
                                  output, folder / 'raw')
            self.assertEqual(output.read_bytes(), b'previous successful output')

    def test_rate_limit_retries_without_live_requests(self):
        session = Mock()
        session.get.side_effect = [
            Mock(status_code=429, headers={'Retry-After': '2'}),
            Mock(status_code=200, json=Mock(return_value={'results': []})),
        ]
        with patch.object(fetch.time, 'sleep') as sleep:
            self.assertEqual(fetch.get_json(session, 2933, {}, 1.1), {'results': []})
        sleep.assert_called_once_with(2.0)
        self.assertEqual(session.get.call_count, 2)


class HourlyDatabaseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.database = self.folder / 'winter.sqlite3'
        self.csv = self.folder / 'hours.csv'
        load_daily(SNAPSHOT / 'daily_pm25.csv', SNAPSHOT / 'selected_stations.csv',
                   self.database, [2933, 2070, 2934, 3277, 2087664],
                   '2025-12-01', '2026-02-28', 'hourly offline regression')

    def query(self, sql):
        with closing(sqlite3.connect(self.database)) as connection:
            return connection.execute(sql).fetchall()

    def import_rows(self, rows):
        self.csv.write_bytes(as_csv(rows))
        return loader.load(self.csv, self.database)

    def test_repeat_import_is_idempotent_and_daily_tables_are_unchanged(self):
        tables = ('locations', 'sensors', 'daily_measurements', 'import_batches')
        before = {t: self.query(f'SELECT * FROM {t} ORDER BY 1, 2') for t in tables}
        row = parsed()
        first = self.import_rows([row])
        second = self.import_rows([row])
        self.assertEqual((first['new_rows'], second['new_rows'],
                          second['already_present_identical']), (1, 0, 1))
        self.assertEqual(second['daily_rows_untouched'], 450)
        self.assertEqual(self.query('SELECT COUNT(*) FROM hourly_import_batches'), [(1,)])
        for table in tables:
            self.assertEqual(self.query(f'SELECT * FROM {table} ORDER BY 1, 2'), before[table])

    def test_conflict_rolls_back_prior_inserts_and_batch_record(self):
        later = parsed(observation('2026-02-15T07:00:00Z', '2026-02-15T08:00:00Z'))
        self.import_rows([later])
        with self.assertRaisesRegex(ValueError, 'Conflicting existing sensor-hour'):
            self.import_rows([parsed(), {**later, 'pm25': 99}])
        self.assertEqual(self.query('SELECT COUNT(*) FROM hourly_measurements'), [(1,)])
        self.assertEqual(self.query('SELECT COUNT(*) FROM hourly_import_batches'), [(1,)])
        self.assertEqual(self.query('SELECT pm25 FROM hourly_measurements'), [(12.5,)])

    def test_invalid_coverage_is_preserved_but_excluded_from_valid_view(self):
        raw = observation()
        raw['coverage']['observedCount'] = 0
        report = self.import_rows([parsed(raw)])
        self.assertEqual((report['stored_hourly_rows'], report['stored_valid_hourly_rows']), (1, 0))
        self.assertEqual(self.query('SELECT quality_status FROM hourly_measurements'),
                         [('invalid_hour_coverage',)])

    def test_unknown_sensor_and_mismatched_station_rollback_schema_changes(self):
        for change in ({'sensor_id': 999999}, {'location_name': 'wrong station'}):
            with self.subTest(change=change):
                with self.assertRaises(ValueError):
                    self.import_rows([{**parsed(), **change}])
                self.assertEqual(self.query("SELECT name FROM sqlite_master WHERE name LIKE 'hourly_%'"), [])


if __name__ == '__main__':
    unittest.main()
