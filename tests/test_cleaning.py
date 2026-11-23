"""Synthetic edge cases are isolated copies; the committed API evidence is immutable."""

import csv
import hashlib
import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from chicago_air_quality import quality as clean_measurements
from chicago_air_quality.database import load
from chicago_air_quality.verification.cleaning import verify, export_results

SAMPLE = Path(__file__).resolve().parents[1] / 'data/samples/2026-11-01_2026-11-07'
SENSORS = [2933, 2934, 12023512]


class CleaningTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.snapshot = self.root / 'snapshot'
        shutil.copytree(SAMPLE, self.snapshot)
        self.db = self.root / 'pilot.sqlite3'

    def seed(self):
        return load(self.snapshot / 'daily_pm25.csv', self.snapshot / 'selected_stations.csv',
                    self.db, SENSORS, '2026-11-01', '2026-11-07', 'test snapshot')

    def clean(self, threshold=100):
        return clean_measurements.clean(self.db, self.snapshot, SENSORS, '2026-11-01', '2026-11-07', threshold)

    def rows(self, query):
        with sqlite3.connect(self.db) as conn:
            return conn.execute(query).fetchall()

    def mutate(self, csv_change, raw_change=None):
        path = self.snapshot / 'daily_pm25.csv'
        with path.open(encoding='utf-8', newline='') as stream:
            reader = csv.DictReader(stream)
            fields, rows = reader.fieldnames, list(reader)
        csv_change(rows)
        with path.open('w', encoding='utf-8', newline='') as stream:
            writer = csv.DictWriter(stream, fields)
            writer.writeheader()
            writer.writerows(rows)
        if raw_change:
            manifest = json.loads((self.snapshot / 'requests.json').read_text())
            for sid in SENSORS:
                name = f'days_{sid}_page_1'
                path = self.snapshot / 'raw' / (name + '.json')
                raw = json.loads(path.read_text())
                raw_change(sid, raw['results'])
                path.write_text(json.dumps(raw), encoding='utf-8')
                manifest[name]['sha256'] = hashlib.sha256(path.read_bytes()).hexdigest()
            (self.snapshot / 'requests.json').write_text(json.dumps(manifest), encoding='utf-8')

    def test_real_sample_and_repeat_preserve_all_source_tables(self):
        self.seed()
        with sqlite3.connect(self.db) as conn:
            before = clean_measurements.source_state(conn)
        first, repeat = self.clean(), self.clean()
        self.assertEqual(first['status_counts'], {'accepted': 17, 'review': 3, 'excluded': 1})
        self.assertEqual(first['raw_records_cross_checked'], 21)
        self.assertEqual(first['run_id'], repeat['run_id'])
        self.assertTrue(repeat['repeat_run'])
        self.assertEqual(self.rows('SELECT count(*) FROM cleaning_runs'), [(1,)])
        self.assertEqual(self.rows('SELECT count(*) FROM analysis_measurements'), [(17,)])
        with sqlite3.connect(self.db) as conn:
            self.assertEqual(before, clean_measurements.source_state(conn))
            self.assertEqual(verify(conn, self.snapshot, first['run_id'])['sql_python_matches'], 21)

    def test_null_zero_negative_high_values_and_source_flags(self):
        def csv_change(rows):
            for index, value in [(1, ''), (2, '0'), (3, '-1'), (4, '999')]:
                rows[index]['pm25'] = value
            rows[5]['has_flags'] = 'True'
            rows[2]['summary_min'] = '0'
            rows[4]['summary_max'] = '999'
        def raw_change(sid, rows):
            if sid == 2933:
                for index, value in [(1, None), (2, 0), (3, -1), (4, 999)]:
                    rows[index]['value'] = value
                rows[5]['flagInfo']['hasFlags'] = True
                rows[2]['summary']['min'] = 0
                rows[4]['summary']['max'] = 999
        self.mutate(csv_change, raw_change)
        self.seed()
        self.clean()
        rows = self.rows('SELECT date_local,status FROM measurement_quality WHERE sensor_id=2933 ORDER BY date_local')
        self.assertEqual([r[1] for r in rows], ['review', 'excluded', 'accepted', 'excluded', 'accepted', 'review', 'accepted'])
        self.assertEqual(self.rows("SELECT pm25 FROM daily_measurements WHERE sensor_id=2933 AND date_local='2026-11-02'"), [(None,)])

    def test_configurable_threshold_does_not_clear_dst_review(self):
        self.seed()
        report = self.clean(75)
        self.assertEqual(report['status_counts'], {'accepted': 18, 'review': 3, 'excluded': 0})
        self.assertEqual(self.rows("SELECT DISTINCT local_day_hours FROM measurement_quality WHERE date_local='2026-11-01'"), [(25.0,)])
        self.clean(100)
        self.assertEqual(self.rows('SELECT count(*) FROM cleaning_runs'), [(2,)])

    def test_missing_entire_sensor_and_date(self):
        self.mutate(lambda rows: rows.__setitem__(slice(None), [r for r in rows if r['sensor_id'] != '12023512' and r['date_local'] != '2026-11-02']),
                    lambda sid, rows: rows.__setitem__(slice(None), [] if sid == 12023512 else [r for r in rows if r['period']['datetimeFrom']['local'][:10] != '2026-11-02']))
        self.seed()
        report = self.clean()
        by_sensor = {s['sensor_id']: s for s in report['sensors']}
        self.assertEqual(len(by_sensor[12023512]['missing_dates']), 7)
        self.assertEqual(by_sensor[2933]['missing_dates'], ['2026-11-02'])

    def test_unknown_coverage_stays_review(self):
        self.mutate(lambda rows: rows[1].update(coverage_observedCount=''),
                    lambda sid, rows: rows[1]['coverage'].update(observedCount=None) if sid == 2933 else None)
        self.seed()
        self.clean()
        self.assertEqual(self.rows("SELECT status FROM measurement_quality WHERE sensor_id=2933 AND date_local='2026-11-02'"), [('review',)])

    def test_duplicate_and_nonfinite_input_are_rejected_before_loading(self):
        self.mutate(lambda rows: rows.append(dict(rows[0])))
        with self.assertRaisesRegex(ValueError, 'Duplicate sensor/date'):
            self.seed()
        self.assertFalse(self.db.exists())
        self.mutate(lambda rows: (rows.pop(), rows[0].update(pm25='nan')))
        with self.assertRaisesRegex(ValueError, 'Non-finite'):
            self.seed()

    def test_unit_mismatch_is_rejected(self):
        self.mutate(lambda rows: rows[0].update(unit='ppm'))
        with self.assertRaisesRegex(ValueError, 'unit mismatch'):
            self.seed()

    def test_raw_checksum_failure_rolls_back_quality_layer(self):
        self.seed()
        with (self.snapshot / 'raw/days_2933_page_1.json').open('a') as stream:
            stream.write(' ')
        with self.assertRaisesRegex(ValueError, 'checksum mismatch'):
            self.clean()
        self.assertEqual(self.rows("SELECT name FROM sqlite_master WHERE name='cleaning_runs'"), [])
        self.assertEqual(self.rows('SELECT count(*) FROM daily_measurements'), [(21,)])

    def test_independent_check_rejects_matching_csv_database_but_different_raw(self):
        self.mutate(lambda rows: rows[1].update(pm25='123'))
        self.seed()
        with self.assertRaisesRegex(ValueError, 'Raw concentration mismatch'):
            self.clean()
        self.assertEqual(self.rows("SELECT name FROM sqlite_master WHERE name='cleaning_runs'"), [])

    def test_database_tampering_detected(self):
        self.seed()
        with sqlite3.connect(self.db) as conn:
            conn.execute('UPDATE daily_measurements SET pm25=123 WHERE sensor_id=2933')
        with self.assertRaisesRegex(ValueError, 'typed values differ'):
            self.clean()

    def test_independent_classifier_catches_bad_sql_decision(self):
        self.seed()
        changed = [(name, severity, '0' if name == 'below_coverage_threshold' else condition)
                   for name, severity, condition in clean_measurements.RULES]
        with patch.object(clean_measurements, 'RULES', changed):
            with self.assertRaisesRegex(ValueError, 'SQL/Python decisions differ'):
                self.clean()
        self.assertEqual(self.rows("SELECT name FROM sqlite_master WHERE name='cleaning_runs'"), [])

    def test_existing_verified_run_survives_later_verification_failure(self):
        self.seed()
        self.clean()
        before = self.rows('SELECT * FROM measurement_quality')
        with patch.object(clean_measurements, 'verify', side_effect=ValueError('Injected verification failure')):
            with self.assertRaisesRegex(ValueError, 'Injected'):
                self.clean(75)
        self.assertEqual(self.rows('SELECT * FROM measurement_quality'), before)
        self.assertEqual(self.rows('SELECT count(*) FROM cleaning_runs'), [(1,)])

    def test_wrong_analysis_view_is_blocked_before_commit(self):
        self.seed()
        self.clean()
        with sqlite3.connect(self.db) as conn:
            conn.execute('DROP VIEW analysis_measurements')
            conn.execute('''CREATE VIEW analysis_measurements AS SELECT q.run_id,q.sensor_id,q.date_local,
                            999.0 AS pm25,d.unit FROM measurement_quality q
                            JOIN daily_measurements d USING(sensor_id,date_local) WHERE q.status='accepted' ''')
        with self.assertRaisesRegex(ValueError, 'Analysis view differs'):
            self.clean()

    def test_exports_are_repeatable_and_not_silently_overwritten(self):
        self.seed()
        report = self.clean()
        destination = self.root / 'exports'
        export_results(self.db, destination, report)
        csv_path = destination / report['run_id'] / 'analysis_ready.csv'
        before = csv_path.read_bytes()
        export_results(self.db, destination, self.clean())
        self.assertEqual(csv_path.read_bytes(), before)
        csv_path.write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'Existing export differs'):
            export_results(self.db, destination, report)
        self.assertEqual(csv_path.read_bytes(), b'changed')
        self.assertFalse(list(destination.glob('.cleaning-*')))

    def test_spring_forward_23_hour_day_is_not_forced_to_24(self):
        def csv_change(rows):
            row = dict(rows[0])
            row.update(date_local='2026-03-08', period_from_utc='2026-03-08T06:00:00Z',
                       period_to_utc='2026-03-09T05:00:00Z', period_from_local='2026-03-08T00:00:00-06:00',
                       period_to_local='2026-03-09T00:00:00-05:00', local_day_hours='23.0',
                       api_period_interval='23:00:00', coverage_expectedCount='23', coverage_observedCount='23',
                       coverage_expectedInterval='23:00:00', coverage_observedInterval='23:00:00',
                       coverage_datetimeFrom_utc='2026-03-08T07:00:00Z', coverage_datetimeFrom_local='2026-03-08T01:00:00-06:00',
                       coverage_datetimeTo_utc='2026-03-09T05:00:00Z', coverage_datetimeTo_local='2026-03-09T00:00:00-05:00',
                       coverage_status='full', review_reasons='')
            rows[:] = [row]
        def raw_change(sid, rows):
            if sid != 2933:
                rows.clear()
                return
            row = rows[0]
            row['period'].update(interval='23:00:00', datetimeFrom={'utc': '2026-03-08T06:00:00Z', 'local': '2026-03-08T00:00:00-06:00'},
                                 datetimeTo={'utc': '2026-03-09T05:00:00Z', 'local': '2026-03-09T00:00:00-05:00'})
            row['coverage'].update(expectedCount=23, observedCount=23, expectedInterval='23:00:00', observedInterval='23:00:00',
                                  datetimeFrom={'utc': '2026-03-08T07:00:00Z', 'local': '2026-03-08T01:00:00-06:00'},
                                  datetimeTo={'utc': '2026-03-09T05:00:00Z', 'local': '2026-03-09T00:00:00-05:00'})
            rows[:] = [row]
        self.mutate(csv_change, raw_change)
        load(self.snapshot / 'daily_pm25.csv', self.snapshot / 'selected_stations.csv', self.db,
             SENSORS, '2026-03-08', '2026-03-08', 'synthetic spring-forward case')
        report = clean_measurements.clean(self.db, self.snapshot, SENSORS, '2026-03-08', '2026-03-08')
        self.assertEqual(report['status_counts'], {'accepted': 1, 'review': 0, 'excluded': 0})
        self.assertEqual(self.rows('SELECT local_day_hours FROM measurement_quality'), [(23.0,)])


if __name__ == '__main__':
    unittest.main()
