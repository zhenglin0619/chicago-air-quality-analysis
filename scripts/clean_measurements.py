"""Create a versioned SQL quality layer; commit only after independent verification."""

import argparse
import hashlib
import json
import math
import re
import sqlite3
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from verify_cleaning import verify, export_results

POLICY_VERSION = 'pilot-conservative-v1'

# SQL owns the quality decisions. Python below only supplies parsed time features.
RULES = [
    ('missing_pm25', 'excluded', 'pm25 IS NULL'),
    ('negative_pm25', 'excluded', 'pm25 < 0'),
    ('below_coverage_threshold', 'excluded', 'percent_coverage BETWEEN 0 AND 100 AND percent_coverage < :threshold'),
    ('source_flagged', 'review', 'has_flags = 1'),
    ('flags_unknown', 'review', 'has_flags IS NULL'),
    ('coverage_unknown', 'review', 'expected_count IS NULL OR observed_count IS NULL OR percent_coverage IS NULL OR complete_pct IS NULL OR expected_seconds IS NULL OR observed_seconds IS NULL'),
    ('coverage_inconsistent', 'review', '''expected_count <= 0 OR observed_count < 0 OR observed_count > expected_count
        OR expected_count != CAST(expected_count AS INTEGER) OR observed_count != CAST(observed_count AS INTEGER)
        OR percent_coverage NOT BETWEEN 0 AND 100 OR complete_pct NOT BETWEEN 0 AND 100
        OR expected_seconds <= 0 OR observed_seconds < 0 OR observed_seconds > expected_seconds
        OR abs(expected_seconds - day_seconds) > 1
        OR abs(100.0 * observed_count / nullif(expected_count, 0) - complete_pct) > 1
        OR abs(100.0 * observed_seconds / nullif(expected_seconds, 0) - percent_coverage) > 1'''),
    ('period_boundary_unconfirmed', 'review', 'period_ok = 0'),
    ('negative_contributing_value', 'review', 'minimum_value < 0'),
    ('summary_inconsistent', 'review', 'minimum_value > maximum_value OR pm25 < minimum_value - 0.01 OR pm25 > maximum_value + 0.01'),
    ('prior_review_unresolved', 'review', 'prior_unresolved = 1'),
]

DDL = [
    '''CREATE TABLE IF NOT EXISTS cleaning_runs (
       run_id TEXT PRIMARY KEY, policy_json TEXT NOT NULL, scope_json TEXT NOT NULL,
       source_sha256 TEXT NOT NULL, snapshot_sha256 TEXT NOT NULL,
       verified INTEGER NOT NULL CHECK(verified IN (0,1))) STRICT''',
    '''CREATE TABLE IF NOT EXISTS measurement_quality (
       run_id TEXT NOT NULL REFERENCES cleaning_runs(run_id),
       sensor_id INTEGER NOT NULL, date_local TEXT NOT NULL,
       status TEXT NOT NULL CHECK(status IN ('accepted','review','excluded')),
       reasons_json TEXT NOT NULL, local_day_hours REAL NOT NULL,
       PRIMARY KEY(run_id,sensor_id,date_local),
       FOREIGN KEY(sensor_id,date_local) REFERENCES daily_measurements(sensor_id,date_local)) STRICT''',
    '''CREATE VIEW IF NOT EXISTS analysis_measurements AS
       SELECT q.run_id, q.sensor_id, s.location_id, l.name AS location_name,
              q.date_local, d.pm25, d.unit, d.observed_count, d.expected_count,
              d.percent_coverage, q.local_day_hours, r.policy_json,
              d.source_batch_id, d.source_row_number
       FROM measurement_quality q JOIN cleaning_runs r USING(run_id)
       JOIN daily_measurements d USING(sensor_id,date_local)
       JOIN sensors s ON s.sensor_id=q.sensor_id JOIN locations l USING(location_id)
       WHERE q.status='accepted' AND r.verified=1''',
]


def encoded(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'))


def duration(value):
    if not value:
        return None
    if not re.fullmatch(r'\d+:\d{2}:\d{2}', value):
        raise ValueError('Malformed duration; expected H+:MM:SS')
    hours, minutes, seconds = map(int, value.split(':'))
    if minutes >= 60 or seconds >= 60:
        raise ValueError('Malformed duration components')
    return hours * 3600 + minutes * 60 + seconds


def features(row):
    raw = json.loads(row['source_row_json'])
    day = date.fromisoformat(row['date_local'])
    zone = ZoneInfo('America/Chicago')
    start = datetime.combine(day, time.min, zone).astimezone(timezone.utc)
    end = datetime.combine(day + timedelta(days=1), time.min, zone).astimezone(timezone.utc)
    period_ok = True
    for key, expected in [('period_from', start), ('period_to', end)]:
        for suffix in ('utc', 'local'):
            value = raw.get(key + '_' + suffix)
            try:
                parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
                expected_offset = timedelta(0) if suffix == 'utc' else expected.astimezone(zone).utcoffset()
                period_ok &= parsed == expected and parsed.utcoffset() == expected_offset
            except (ValueError, AttributeError):
                period_ok = False
    prior = set(json.loads(row['review_reasons_json']))
    # Partial coverage is handled by the explicit threshold; other inherited reasons stay visible.
    prior_unresolved = bool(prior - {'coverage_partial', 'coverage_inconsistent', 'coverage_unknown',
                                    'missing_pm25', 'negative_pm25', 'source_flagged', 'flags_unknown'})
    if 'coverage_inconsistent' in prior or 'coverage_unknown' in prior:
        prior_unresolved = True
    def optional_float(key):
        value = raw.get(key)
        return None if value in (None, '') else float(value)
    values = (optional_float('coverage_percentComplete'), optional_float('summary_min'), optional_float('summary_max'))
    if any(v is not None and not math.isfinite(v) for v in values):
        raise ValueError('Non-finite source quality field')
    return ((end - start).total_seconds(), duration(raw.get('coverage_expectedInterval')),
            duration(raw.get('coverage_observedInterval')), values[0], int(period_ok), values[1],
            int(prior_unresolved), values[2])


def clean(database, snapshot, sensors, start, end, threshold=100):
    if not math.isfinite(threshold) or not 0 <= threshold <= 100:
        raise ValueError('Coverage threshold must be finite and between 0 and 100')
    if not sensors or len(set(sensors)) != len(sensors) or any(s <= 0 for s in sensors):
        raise ValueError('Specify distinct positive sensor IDs')
    for value in (start, end):
        if date.fromisoformat(value).isoformat() != value:
            raise ValueError('Use YYYY-MM-DD dates')
    if start > end:
        raise ValueError('Date range is reversed')
    database, snapshot = Path(database), Path(snapshot)
    if not database.is_file():
        raise ValueError('Import the source data with load_database.py first')
    # Identity is deterministic and includes the evidence manifest as well as source CSV bytes.
    source_hash = hashlib.sha256((snapshot / 'daily_pm25.csv').read_bytes()).hexdigest()
    snapshot_hash = hashlib.sha256((snapshot / 'requests.json').read_bytes() +
                                   (snapshot / 'selected_stations.csv').read_bytes()).hexdigest()
    policy = {'version': POLICY_VERSION, 'min_coverage': threshold,
              'provisional': True, 'timezone': 'America/Chicago', 'percentage_tolerance': 1}
    scope = {'sensors': sorted(sensors), 'date_from': start, 'date_to': end}
    run_id = hashlib.sha256(encoded([policy, scope, source_hash, snapshot_hash]).encode()).hexdigest()
    conn = sqlite3.connect(database, isolation_level=None, timeout=30)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute('PRAGMA foreign_keys=ON')
        conn.execute('BEGIN IMMEDIATE')
        if conn.execute('PRAGMA user_version').fetchone()[0] != 1:
            raise ValueError('Expected the existing loader schema version 1')
        before = source_state(conn)
        for statement in DDL:
            conn.execute(statement)
        old = conn.execute('SELECT * FROM cleaning_runs WHERE run_id=?', (run_id,)).fetchone()
        if old and old['verified'] != 1:
            raise ValueError('Existing unverified run requires review')
        placeholders = ','.join('?' for _ in sensors)
        rows = conn.execute(f'''SELECT d.* FROM daily_measurements d
            WHERE sensor_id IN ({placeholders}) AND date_local BETWEEN ? AND ?
            ORDER BY sensor_id,date_local''', (*sensors, start, end)).fetchall()
        conn.execute('''CREATE TEMP TABLE quality_input AS SELECT d.*,
                     0.0 AS day_seconds, NULL AS expected_seconds, NULL AS observed_seconds,
                     NULL AS complete_pct, 0 AS period_ok, NULL AS minimum_value,
                     0 AS prior_unresolved, NULL AS maximum_value FROM daily_measurements d WHERE 0''')
        for row in rows:
            values = (*tuple(row), *features(row))
            conn.execute('INSERT INTO quality_input VALUES (' + ','.join('?' for _ in values) + ')', values)
        union = ' UNION ALL '.join(
            f"SELECT sensor_id,date_local,'{reason}' AS reason,'{severity}' AS severity FROM quality_input WHERE {condition}"
            for reason, severity, condition in RULES)
        conn.execute('CREATE TEMP TABLE decisions AS ' + union, {'threshold': threshold})
        decisions = conn.execute('''SELECT i.sensor_id,i.date_local,
            CASE WHEN EXISTS(SELECT 1 FROM decisions f WHERE f.sensor_id=i.sensor_id AND f.date_local=i.date_local AND severity='excluded') THEN 'excluded'
                 WHEN EXISTS(SELECT 1 FROM decisions f WHERE f.sensor_id=i.sensor_id AND f.date_local=i.date_local) THEN 'review'
                 ELSE 'accepted' END AS status,
            (SELECT json_group_array(reason) FROM
              (SELECT reason FROM decisions f WHERE f.sensor_id=i.sensor_id AND f.date_local=i.date_local ORDER BY reason)) AS reasons_json,
            day_seconds/3600.0 AS local_day_hours
            FROM quality_input i ORDER BY sensor_id,date_local''').fetchall()
        if not old:
            conn.execute('INSERT INTO cleaning_runs VALUES (?,?,?,?,?,0)',
                         (run_id, encoded(policy), encoded(scope), source_hash, snapshot_hash))
            conn.executemany('INSERT INTO measurement_quality VALUES (?,?,?,?,?,?)',
                             [(run_id, *tuple(row)) for row in decisions])
        else:
            existing = conn.execute('''SELECT sensor_id,date_local,status,reasons_json,local_day_hours
                                       FROM measurement_quality WHERE run_id=? ORDER BY sensor_id,date_local''', (run_id,)).fetchall()
            if [tuple(r) for r in existing] != [tuple(r) for r in decisions]:
                raise ValueError('Existing quality result differs; no automatic overwrite')
        # This flag is invisible to other connections until the verified transaction commits.
        conn.execute('UPDATE cleaning_runs SET verified=1 WHERE run_id=?', (run_id,))
        # Independent module also checks the final view, using original CSV/API evidence.
        report = verify(conn, snapshot, run_id)
        if source_state(conn) != before:
            raise ValueError('Source tables changed during cleaning')
        visible = conn.execute('SELECT count(*) FROM analysis_measurements WHERE run_id=?', (run_id,)).fetchone()[0]
        if visible != report['status_counts']['accepted']:
            raise ValueError('Analysis view count differs from independently verified result')
        if conn.execute('PRAGMA foreign_key_check').fetchall() or conn.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise ValueError('Database integrity check failed')
        conn.execute('COMMIT')
        report['source_tables_unchanged'] = True
        report['repeat_run'] = bool(old)
        return report
    except Exception:
        if conn.in_transaction:
            conn.execute('ROLLBACK')
        raise
    finally:
        conn.close()


def source_state(conn):
    return {table: [tuple(row) for row in conn.execute(f'SELECT * FROM {table} ORDER BY 1,2')]
            for table in ('locations', 'sensors', 'daily_measurements', 'import_batches')}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', type=Path, required=True)
    parser.add_argument('--snapshot', type=Path, required=True)
    parser.add_argument('--sensors', type=int, nargs='+', required=True)
    parser.add_argument('--date-from', required=True)
    parser.add_argument('--date-to', required=True)
    parser.add_argument('--min-coverage', type=float, default=100)
    parser.add_argument('--output-dir', type=Path, default=Path('data/cleaning'))
    args = parser.parse_args()
    safe_output = False
    try:
        # Never write exports over the evidence or source database.
        target = args.output_dir.resolve()
        if target == args.snapshot.resolve() or args.snapshot.resolve() in target.parents or target == args.database.resolve().parent:
            raise ValueError('Choose an output directory separate from source evidence and database')
        safe_output = True
        report = clean(args.database, args.snapshot, args.sensors, args.date_from, args.date_to, args.min_coverage)
        export_results(args.database, args.output_dir, report)
    except (ValueError, OSError, sqlite3.Error, KeyError) as exc:
        if safe_output:
            args.output_dir.mkdir(parents=True, exist_ok=True)
            failure = {'status': 'failed', 'database': str(args.database), 'snapshot': str(args.snapshot),
                       'sensors': args.sensors, 'date_from': args.date_from, 'date_to': args.date_to,
                       'error': str(exc), 'note': 'Cleaning transactions roll back on verification failure. An export failure can occur after a successful database commit.'}
            (args.output_dir / 'failure.json').write_text(json.dumps(failure, indent=2) + '\n', encoding='utf-8')
        parser.exit(1, f'Cleaning failed: {exc}\n')
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
