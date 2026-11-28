"""Add OpenAQ hourly PM2.5 records to the team's EXISTING SQLite database.

No schema changes to locations/sensors/daily_measurements. All operations are
transactional. Re-importing identical sensor-hours is safe; conflicting changes
cause a rollback rather than silently replacing the existing evidence.

Run from repository root:
 python scripts/load_hourly_database.py --csv data/hourly/hourly_pm25.csv \
   --database data/workflow/air_quality.sqlite3
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

PROJECT = Path(__file__).resolve().parents[1]
TZ = ZoneInfo('America/Chicago')
MEASUREMENT_COLUMNS = {
    'sensor_id','location_name','datetime_utc','interval_end_utc',
    'date_local','hour_local','pm25','unit','has_flags','observed_count',
    'expected_count','percent_coverage','quality_status'
}

DDL = [
    '''CREATE TABLE IF NOT EXISTS hourly_import_batches (
         batch_id TEXT PRIMARY KEY, source_file TEXT NOT NULL,
         file_sha256 TEXT NOT NULL, imported_at_utc TEXT NOT NULL,
         row_count INTEGER NOT NULL CHECK(row_count>=0)
    ) STRICT''',
    '''CREATE TABLE IF NOT EXISTS hourly_measurements (
         sensor_id INTEGER NOT NULL REFERENCES sensors(sensor_id),
         datetime_utc TEXT NOT NULL,
         interval_end_utc TEXT NOT NULL,
         date_local TEXT NOT NULL,
         hour_local INTEGER NOT NULL CHECK(hour_local BETWEEN 0 AND 23),
         pm25 REAL, unit TEXT NOT NULL CHECK(unit='µg/m³'),
         has_flags INTEGER CHECK(has_flags IN (0,1)),
         observed_count REAL, expected_count REAL, percent_coverage REAL,
         quality_status TEXT NOT NULL,
         location_name TEXT NOT NULL,
         source_batch_id TEXT NOT NULL REFERENCES hourly_import_batches(batch_id),
         PRIMARY KEY(sensor_id, datetime_utc)
    ) STRICT''',
    'CREATE INDEX IF NOT EXISTS idx_hourly_date ON hourly_measurements(date_local, sensor_id)',
    'CREATE INDEX IF NOT EXISTS idx_hourly_quality ON hourly_measurements(quality_status, datetime_utc)',
    '''CREATE VIEW IF NOT EXISTS hourly_valid AS
       SELECT sensor_id, datetime_utc, interval_end_utc, date_local, hour_local,
              pm25, unit, location_name, percent_coverage, observed_count, expected_count
       FROM hourly_measurements WHERE quality_status='valid' AND pm25 IS NOT NULL''',
    '''CREATE VIEW IF NOT EXISTS hourly_daily_summary AS
       SELECT sensor_id, date_local, COUNT(*) AS usable_hours,
              AVG(pm25) AS mean_from_hours, MIN(pm25) AS min_from_hours,
              MAX(pm25) AS max_from_hours
       FROM hourly_valid GROUP BY sensor_id,date_local'''
]


def parse_utc(text: str) -> datetime:
    value = datetime.fromisoformat(str(text).replace('Z','+00:00'))
    if value.tzinfo is None or value.utcoffset() != timedelta(0):
        raise ValueError('datetime_utc and interval_end_utc must be explicit UTC timestamps')
    return value.astimezone(timezone.utc)


def nullable_num(value, *, low=None, high=None):
    if value in ('', None):
        return None
    number = float(value)
    if not math.isfinite(number):
        raise ValueError('Nonfinite numeric value in hourly source')
    if low is not None and number < low or high is not None and number > high:
        raise ValueError('Hourly coverage field outside allowed range')
    return number


def nullable_flag(value):
    value = str(value).strip().lower()
    if value in ('','none','null','nan'): return None
    if value in ('true','1'): return 1
    if value in ('false','0'): return 0
    raise ValueError(f'Unrecognized flag: {value!r}')


def canonical_status(value, flags, coverage, observed, expected):
    if value is None: return 'missing_value'
    if value < 0: return 'negative_value'
    if flags == 1: return 'api_flagged'
    if flags is None: return 'unknown_flag'
    if coverage is not None and not 0 <= coverage <= 100:
        return 'invalid_hour_coverage'
    if observed is not None and (observed < 0 or not float(observed).is_integer()):
        return 'invalid_hour_coverage'
    if expected is not None and (expected <= 0 or not float(expected).is_integer()):
        return 'invalid_hour_coverage'
    if expected is not None and observed is not None and observed > expected:
        return 'invalid_hour_coverage'
    if observed == 0 and coverage is not None and coverage > 0:
        return 'invalid_hour_coverage'
    if coverage is None or observed is None or expected is None:
        return 'unknown_hour_coverage'
    if coverage < 75: return 'low_hour_coverage'
    return 'valid'


def parse_source(raw: bytes) -> list[tuple]:
    text = raw.decode('utf-8-sig')
    reader = csv.DictReader(io.StringIO(text, newline=''))
    names = reader.fieldnames or []
    if len(set(names)) != len(names) or not MEASUREMENT_COLUMNS.issubset(names):
        raise ValueError('Hourly CSV missing required fields or contains duplicate headers')
    seen = set()
    output = []
    for line, row in enumerate(reader,2):
        if None in row or None in row.values():
            raise ValueError(f'Line {line}: malformed CSV row')
        sid = int(row['sensor_id'])
        if sid <= 0 or str(sid) != row['sensor_id'].strip():
            raise ValueError(f'Line {line}: invalid sensor ID')
        start = parse_utc(row['datetime_utc'])
        end = parse_utc(row['interval_end_utc'])
        if end-start != timedelta(hours=1):
            raise ValueError(f'Line {line}: expected one-hour interval')
        local = start.astimezone(TZ)
        if row['date_local'] != local.date().isoformat() or int(row['hour_local']) != local.hour:
            raise ValueError(f'Line {line}: Chicago-local date/hour does not match UTC')
        if row['unit'] not in ('µg/m³','μg/m³','ug/m3','µg/m3','μg/m3'):
            raise ValueError(f'Line {line}: unsupported unit {row["unit"]!r}')
        value = nullable_num(row['pm25'])
        obs = nullable_num(row['observed_count'])
        expected = nullable_num(row['expected_count'])
        coverage = nullable_num(row['percent_coverage'])
        flags = nullable_flag(row['has_flags'])
        status = canonical_status(value,flags,coverage,obs,expected)
        # The importer independently verifies quality instead of trusting CSV labels.
        supplied_status = row['quality_status']
        if supplied_status == 'unknown_coverage':
            supplied_status = 'unknown_hour_coverage'
        if supplied_status != status:
            raise ValueError(f'Line {line}: CSV quality_status disagrees with checked fields ({status})')
        key=(sid,start.isoformat())
        if key in seen: raise ValueError(f'Line {line}: duplicate sensor-hour {key}')
        seen.add(key)
        output.append((sid,start.isoformat(),end.isoformat(),local.date().isoformat(),local.hour,
                       value,'µg/m³',flags,obs,expected,coverage,status,row['location_name'].strip()))
    return output


def load(csv_path: Path, db_path: Path) -> dict:
    if not csv_path.is_file(): raise FileNotFoundError(csv_path)
    if not db_path.is_file():
        raise FileNotFoundError(f'Team daily SQLite DB not found: {db_path}. Run scripts/load_database.py first.')
    raw=csv_path.read_bytes()
    rows=parse_source(raw)
    if not rows: raise ValueError('No hourly observations in CSV; refusing empty import')
    file_hash=hashlib.sha256(raw).hexdigest()
    batch_id=hashlib.sha256(('openaq-v3-hours:'+file_hash).encode()).hexdigest()
    connection=sqlite3.connect(db_path,timeout=30,isolation_level=None)
    inserted=unchanged=0
    try:
        connection.execute('PRAGMA foreign_keys=ON')
        connection.execute('BEGIN IMMEDIATE')
        if not connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='sensors'").fetchone():
            raise RuntimeError('Expected team sensors table is missing')
        for ddl in DDL: connection.execute(ddl)
        sensors={int(i):n for i,n in connection.execute('''SELECT s.sensor_id,l.name
                 FROM sensors s JOIN locations l ON l.location_id=s.location_id''')}
        missing=sorted(set(r[0] for r in rows)-sensors.keys())
        if missing: raise ValueError(f'Sensors not in team database: {missing}. Load daily metadata first.')
        for r in rows:
            if r[12] != sensors[r[0]]:
                raise ValueError(f'Sensor {r[0]} station name conflicts with existing database: {r[12]} vs {sensors[r[0]]}')
        connection.execute('INSERT OR IGNORE INTO hourly_import_batches VALUES (?,?,?,?,?)',
                           (batch_id,str(csv_path),file_hash,datetime.now(timezone.utc).isoformat(),len(rows)))
        cols='''sensor_id,datetime_utc,interval_end_utc,date_local,hour_local,pm25,unit,
                has_flags,observed_count,expected_count,percent_coverage,quality_status,location_name'''
        for row in rows:
            existing=connection.execute(f'''SELECT {cols} FROM hourly_measurements
                    WHERE sensor_id=? AND datetime_utc=?''',(row[0],row[1])).fetchone()
            if existing is not None:
                if tuple(existing) != row:
                    raise ValueError(f'Conflicting existing sensor-hour {row[0]} {row[1]}; transaction rolled back')
                unchanged+=1
                continue
            connection.execute('''INSERT INTO hourly_measurements (
                    sensor_id,datetime_utc,interval_end_utc,date_local,hour_local,
                    pm25,unit,has_flags,observed_count,expected_count,percent_coverage,
                    quality_status,location_name,source_batch_id)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',(*row,batch_id))
            inserted+=1
        integrity=connection.execute('PRAGMA foreign_key_check').fetchall()
        if integrity: raise RuntimeError(f'Foreign key integrity errors: {integrity[:3]}')
        connection.execute('COMMIT')
        report={'input_rows':len(rows),'new_rows':inserted,'already_present_identical':unchanged,
                'stored_hourly_rows':connection.execute('SELECT COUNT(*) FROM hourly_measurements').fetchone()[0],
                'stored_valid_hourly_rows':connection.execute('SELECT COUNT(*) FROM hourly_valid').fetchone()[0],
                'daily_rows_untouched':connection.execute('SELECT COUNT(*) FROM daily_measurements').fetchone()[0],
                'database':str(db_path)}
        return report
    except Exception:
        if connection.in_transaction: connection.execute('ROLLBACK')
        raise
    finally:
        connection.close()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--csv',type=Path,default=PROJECT/'data/hourly/hourly_pm25.csv')
    parser.add_argument('--database',type=Path,default=PROJECT/'data/workflow/air_quality.sqlite3')
    args=parser.parse_args()
    print(json.dumps(load(args.csv,args.database),indent=2,ensure_ascii=False))

if __name__=='__main__': main()
