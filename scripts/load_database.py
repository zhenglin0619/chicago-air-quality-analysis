"""Validate and load existing daily PM2.5 CSV files without cleaning observations."""

import argparse
import csv
import hashlib
import io
import json
import math
import sqlite3
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo


SCHEMA = [
    """CREATE TABLE IF NOT EXISTS import_batches (
        batch_id TEXT PRIMARY KEY,
        measurements_file TEXT NOT NULL, measurements_sha256 TEXT NOT NULL,
        metadata_file TEXT NOT NULL, metadata_sha256 TEXT NOT NULL,
        source_reference TEXT NOT NULL, scope_json TEXT NOT NULL,
        imported_at_utc TEXT NOT NULL
    ) STRICT""",
    """CREATE TABLE IF NOT EXISTS locations (
        location_id INTEGER PRIMARY KEY CHECK(location_id > 0),
        name TEXT NOT NULL, latitude REAL NOT NULL CHECK(latitude BETWEEN -90 AND 90),
        longitude REAL NOT NULL CHECK(longitude BETWEEN -180 AND 180),
        timezone TEXT NOT NULL
    ) STRICT""",
    """CREATE TABLE IF NOT EXISTS sensors (
        sensor_id INTEGER PRIMARY KEY CHECK(sensor_id > 0),
        location_id INTEGER NOT NULL REFERENCES locations(location_id),
        parameter TEXT NOT NULL CHECK(parameter = 'pm25'),
        unit TEXT NOT NULL CHECK(unit = 'µg/m³'),
        metadata_json TEXT NOT NULL,
        source_batch_id TEXT NOT NULL REFERENCES import_batches(batch_id)
    ) STRICT""",
    """CREATE TABLE IF NOT EXISTS daily_measurements (
        sensor_id INTEGER NOT NULL REFERENCES sensors(sensor_id),
        date_local TEXT NOT NULL CHECK(length(date_local) = 10),
        pm25 REAL, unit TEXT NOT NULL CHECK(unit = 'µg/m³'),
        period_from_utc TEXT,
        observed_count REAL, expected_count REAL, percent_coverage REAL,
        has_flags INTEGER CHECK(has_flags IN (0, 1)),
        review_reasons_json TEXT NOT NULL,
        source_row_json TEXT NOT NULL,
        source_row_number INTEGER NOT NULL CHECK(source_row_number >= 2),
        source_batch_id TEXT NOT NULL REFERENCES import_batches(batch_id),
        PRIMARY KEY(sensor_id, date_local)
    ) STRICT""",
]


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'))


def read_csv(path, required):
    raw = Path(path).read_bytes()
    reader = csv.DictReader(io.StringIO(raw.decode('utf-8-sig'), newline=''))
    fields = reader.fieldnames or []
    if len(set(fields)) != len(fields) or not set(required).issubset(fields):
        raise ValueError(f'{Path(path).name}: missing or duplicate column headers')
    rows = list(reader)
    if any(None in row or None in row.values() for row in rows):
        raise ValueError(f'{Path(path).name}: malformed CSV row')
    return rows, hashlib.sha256(raw).hexdigest(), fields


def positive_id(value):
    if not str(value).isascii() or not str(value).isdecimal() or int(value) <= 0:
        raise ValueError('IDs must be positive integers')
    return int(value)


def iso_date(value):
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError('Dates must use YYYY-MM-DD')
    return parsed


def number(value):
    if value == '':
        return None
    result = float(value)
    if not math.isfinite(result):
        raise ValueError('Non-finite numeric value; preserve the source and review it')
    return result


def flag(value):
    if value == '':
        return None
    if value.lower() in ('true', '1'):
        return 1
    if value.lower() in ('false', '0'):
        return 0
    raise ValueError('has_flags must be true, false, 1, 0, or empty')


def prepare(measurements, metadata, sensor_ids, start, end):
    """Reject ambiguous structure; retain questionable but interpretable values."""
    selected = set(sensor_ids)
    if not selected or len(selected) != len(sensor_ids) or any(s <= 0 for s in selected):
        raise ValueError('Specify distinct positive sensor IDs')
    first, last = iso_date(start), iso_date(end)
    if first > last:
        raise ValueError('date-from must not exceed date-to')
    meta_rows, meta_sha, _ = read_csv(metadata, [
        'sensor_id', 'location_id', 'location_name', 'parameter', 'unit',
        'latitude', 'longitude', 'timezone',
    ])
    sensors, locations = {}, {}
    for row in meta_rows:
        sid = positive_id(row['sensor_id'])
        if sid not in selected:
            continue
        if sid in sensors:
            raise ValueError(f'Duplicate metadata for sensor {sid}')
        lid = positive_id(row['location_id'])
        if row['parameter'] != 'pm25' or row['unit'] != 'µg/m³':
            raise ValueError(f'Sensor {sid}: expected pm25 in µg/m³; no unit conversion performed')
        if not row['location_name'] or row['timezone'] != 'America/Chicago':
            raise ValueError(f'Sensor {sid}: missing name or unsupported timezone')
        lat, lon = number(row['latitude']), number(row['longitude'])
        if lat is None or lon is None or not -90 <= lat <= 90 or not -180 <= lon <= 180:
            raise ValueError(f'Sensor {sid}: invalid coordinates')
        location = (lid, row['location_name'], lat, lon, row['timezone'])
        if lid in locations and locations[lid] != location:
            raise ValueError(f'Conflicting metadata for location {lid}')
        locations[lid] = location
        sensors[sid] = row
    if selected != set(sensors):
        raise ValueError(f'Missing metadata for sensors {sorted(selected - set(sensors))}')

    rows, data_sha, fields = read_csv(measurements, ['sensor_id', 'has_flags'])
    # Both repository exporters are accepted; metadata supplies units absent in the older format.
    sample = 'date_local' in fields
    mapping = ({'date': 'date_local', 'value': 'pm25', 'utc': 'period_from_utc',
                'observed': 'coverage_observedCount', 'expected': 'coverage_expectedCount',
                'percent': 'coverage_percentCoverage'} if sample else
               {'date': 'date', 'value': 'value', 'utc': 'datetime_from_utc',
                'observed': 'observed_hours', 'expected': 'expected_hours',
                'percent': 'percent_coverage'})
    if not set(mapping.values()).issubset(fields) or (sample and 'unit' not in fields):
        raise ValueError('Unrecognized measurement CSV schema')
    records = {}
    for line, row in enumerate(rows, 2):
        sid = positive_id(row['sensor_id'])
        day = iso_date(row[mapping['date']])
        if sid not in selected or not first <= day <= last:
            raise ValueError(f'Row {line}: outside the explicit sensor/date scope; no rows silently dropped')
        meta = sensors[sid]
        if sample and row['unit'] != meta['unit']:
            raise ValueError(f'Row {line}: measurement/metadata unit mismatch')
        if 'location_id' in row and positive_id(row['location_id']) != int(meta['location_id']):
            raise ValueError(f'Row {line}: measurement/metadata location mismatch')
        if 'timezone' in row and row['timezone'] != meta['timezone']:
            raise ValueError(f'Row {line}: measurement/metadata timezone mismatch')
        utc = row[mapping['utc']]
        if utc:
            instant = datetime.fromisoformat(utc.replace('Z', '+00:00'))
            if instant.utcoffset() != timedelta(0):
                raise ValueError(f'Row {line}: UTC timestamp must have a zero offset')
            if instant.astimezone(ZoneInfo(meta['timezone'])).date() != day:
                raise ValueError(f'Row {line}: UTC timestamp does not match the local date')
        value = number(row[mapping['value']])
        observed, expected, percent = (number(row[mapping[key]]) for key in ('observed', 'expected', 'percent'))
        has_flags = flag(row['has_flags'])
        reasons = set(filter(None, row.get('review_reasons', '').split(';')))
        if value is None:
            reasons.add('missing_pm25')
        elif value < 0:
            reasons.add('negative_pm25')
        if not utc:
            reasons.add('missing_period_start')
        if has_flags is None:
            reasons.add('flags_unknown')
        elif has_flags:
            reasons.add('source_flagged')
        if any(v is None for v in (observed, expected, percent)):
            reasons.add('coverage_unknown')
        if observed is not None and expected is not None:
            if observed < expected:
                reasons.add('coverage_partial')
            if expected <= 0 or observed < 0 or observed > expected:
                reasons.add('coverage_inconsistent')
        if percent is not None:
            if percent < 100:
                reasons.add('coverage_partial')
            if not 0 <= percent <= 100:
                reasons.add('coverage_inconsistent')
        if row.get('coverage_status') not in (None, '', 'full'):
            reasons.add('coverage_' + row['coverage_status'])
        key = (sid, day.isoformat())
        if key in records:
            raise ValueError(f'Duplicate sensor/date {key}; resolve upstream, including identical duplicates')
        records[key] = (sid, day.isoformat(), value, meta['unit'], utc or None,
                        observed, expected, percent, has_flags, canonical(sorted(reasons)),
                        canonical(row), line)
    scope = {'sensors': sorted(selected), 'date_from': start, 'date_to': end}
    return locations, sensors, records, data_sha, meta_sha, scope


def load(measurements, metadata, database, sensor_ids, start, end, source_reference):
    locations, sensors, records, data_sha, meta_sha, scope = prepare(
        measurements, metadata, sensor_ids, start, end)
    batch_id = hashlib.sha256(canonical([data_sha, meta_sha, scope, source_reference]).encode()).hexdigest()
    Path(database).parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database, timeout=30, isolation_level=None)
    inserted = 0
    try:
        connection.execute('PRAGMA foreign_keys = ON')
        connection.execute('BEGIN IMMEDIATE')
        version = connection.execute('PRAGMA user_version').fetchone()[0]
        if version not in (0, 1):
            raise ValueError(f'Unsupported database schema version {version}')
        if version == 0 and connection.execute("SELECT 1 FROM sqlite_master WHERE type='table'").fetchone():
            raise ValueError('Refusing to initialize an unrelated existing database')
        for statement in SCHEMA:
            connection.execute(statement)
        connection.execute('PRAGMA user_version = 1')
        connection.execute('INSERT OR IGNORE INTO import_batches VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                           (batch_id, Path(measurements).name, data_sha, Path(metadata).name,
                            meta_sha, source_reference, canonical(scope), datetime.now(timezone.utc).isoformat()))
        for lid, row in locations.items():
            old = connection.execute('SELECT * FROM locations WHERE location_id = ?', (lid,)).fetchone()
            if old and old != row:
                raise ValueError(f'Existing location {lid} differs; no automatic overwrite')
            connection.execute('INSERT OR IGNORE INTO locations VALUES (?, ?, ?, ?, ?)', row)
        for sid, row in sensors.items():
            data = (sid, int(row['location_id']), row['parameter'], row['unit'], canonical(row))
            old = connection.execute('SELECT sensor_id, location_id, parameter, unit, metadata_json FROM sensors WHERE sensor_id = ?', (sid,)).fetchone()
            if old and old != data:
                raise ValueError(f'Existing sensor {sid} differs; review metadata changes explicitly')
            connection.execute('INSERT OR IGNORE INTO sensors VALUES (?, ?, ?, ?, ?, ?)', (*data, batch_id))
        for key, row in records.items():
            old = connection.execute('SELECT * FROM daily_measurements WHERE sensor_id = ? AND date_local = ?', key).fetchone()
            if old:
                if old[:11] != row[:11]:
                    raise ValueError(f'Existing sensor/date {key} differs; no automatic overwrite')
            else:
                connection.execute('INSERT INTO daily_measurements VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)', (*row, batch_id))
                inserted += 1
            stored = connection.execute('SELECT * FROM daily_measurements WHERE sensor_id = ? AND date_local = ?', key).fetchone()
            if stored[:11] != row[:11]:
                raise RuntimeError(f'Round-trip verification failed for {key}')
        foreign_keys = connection.execute('PRAGMA foreign_key_check').fetchall()
        integrity = connection.execute('PRAGMA integrity_check').fetchall()
        if foreign_keys or integrity != [('ok',)]:
            raise RuntimeError('Database integrity check failed')
        expected_dates = {(iso_date(start) + timedelta(days=i)).isoformat()
                          for i in range((iso_date(end) - iso_date(start)).days + 1)}
        by_sensor = []
        for sid in sorted(sensors):
            stored = connection.execute('SELECT date_local, pm25, review_reasons_json FROM daily_measurements WHERE sensor_id=? AND date_local BETWEEN ? AND ? ORDER BY date_local', (sid, start, end)).fetchall()
            input_dates = {key[1] for key in records if key[0] == sid}
            by_sensor.append({'sensor_id': sid, 'location_name': sensors[sid]['location_name'],
                              'input_dates': len(input_dates), 'database_dates': len(stored),
                              'first_date': stored[0][0] if stored else None,
                              'last_date': stored[-1][0] if stored else None,
                              'input_missing_dates': sorted(expected_dates - input_dates),
                              'database_missing_dates': sorted(expected_dates - {r[0] for r in stored}),
                              'null_pm25': sum(r[1] is None for r in stored),
                              'review': [{'date': r[0], 'reasons': json.loads(r[2])} for r in stored if json.loads(r[2])]})
        totals = {table: connection.execute(f'SELECT count(*) FROM {table}').fetchone()[0]
                  for table in ('locations', 'sensors', 'daily_measurements', 'import_batches')}
        report = {'batch_id': batch_id, 'measurements_sha256': data_sha, 'metadata_sha256': meta_sha,
                  'scope': scope, 'input_rows': len(records), 'inserted_rows': inserted,
                  'unchanged_rows': len(records) - inserted, 'totals': totals,
                  'round_trip_verified_rows': len(records), 'integrity_check': 'ok',
                  'foreign_key_violations': len(foreign_keys),
                  'duplicate_sensor_dates': connection.execute('SELECT count(*) FROM (SELECT sensor_id, date_local FROM daily_measurements GROUP BY sensor_id, date_local HAVING count(*) > 1)').fetchone()[0],
                  'units': [r[0] for r in connection.execute('SELECT DISTINCT unit FROM daily_measurements ORDER BY unit')],
                  'sensors': by_sensor,
                  'note': 'Review flags are retained, not cleaned. A row without a flag is not certified analysis-ready.'}
        connection.execute('COMMIT')
        return report
    except Exception:
        if connection.in_transaction:
            connection.execute('ROLLBACK')
        raise
    finally:
        connection.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--measurements', type=Path, required=True)
    parser.add_argument('--metadata', type=Path, required=True)
    parser.add_argument('--database', type=Path, default=Path('data/database/air_quality.sqlite3'))
    parser.add_argument('--sensors', type=int, nargs='+', required=True)
    parser.add_argument('--date-from', required=True)
    parser.add_argument('--date-to', required=True)
    parser.add_argument('--source-reference', required=True, help='Non-secret source description or revision URL')
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    paths = [p.resolve() for p in (args.measurements, args.metadata, args.database, args.report) if p is not None]
    if len(paths) != len(set(paths)):
        parser.error('Input, database, and report paths must be distinct')
    try:
        report = load(args.measurements, args.metadata, args.database, args.sensors,
                      args.date_from, args.date_to, args.source_reference)
    except (ValueError, OSError, sqlite3.Error) as exc:
        parser.exit(1, f'Import failed; no partial database changes: {exc}\n')
    output = json.dumps(report, indent=2, ensure_ascii=False) + '\n'
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(output, encoding='utf-8')
    print(output, end='')


if __name__ == '__main__':
    main()
