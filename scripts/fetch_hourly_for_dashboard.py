"""Retrieve *real* OpenAQ hourly PM2.5 values for the existing Chicago dashboard.

Put this file at: scripts/fetch_hourly_for_dashboard.py

A quick smoke test (no changes to the team's daily pipeline):
    python scripts/fetch_hourly_for_dashboard.py --sensors 2070 --start 2026-02-01 --end 2026-02-07 --output data/hourly/test_alsip.csv

Complete winter snapshot:
    python scripts/fetch_hourly_for_dashboard.py

Data is stored separately under data/hourly/. No API key is written to files.
"""
from __future__ import annotations

import argparse
import calendar
import csv
import json
import math
import os
import time
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
STATIONS_CSV = ROOT / "data/samples/2025-12-01_2026-02-28/selected_stations.csv"
API = "https://api.openaq.org/v3"
DEFAULT_SENSORS = (2933, 2070, 2934, 3277, 2087664)
LIMIT = 1000
FIELDS = (
    "sensor_id", "location_name", "datetime_utc", "datetime_local", "interval_end_utc",
    "date_local", "hour_local", "pm25", "unit", "has_flags", "observed_count",
    "expected_count", "percent_coverage", "quality_status"
)


def sensors_metadata(path: Path = STATIONS_CSV) -> dict[int, dict]:
    with path.open(encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    answer = {}
    for row in rows:
        if row["parameter"].lower() != "pm25":
            continue
        answer[int(row["sensor_id"])] = row
    return answer


def numeric(value):
    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError):
        return None


def coverage_status(coverage):
    """Screen hourly coverage without equating time coverage with count completeness."""
    percent = numeric(coverage.get("percentCoverage"))
    observed = numeric(coverage.get("observedCount"))
    expected = numeric(coverage.get("expectedCount"))
    for key, number in (("percentCoverage", percent), ("observedCount", observed),
                        ("expectedCount", expected)):
        if coverage.get(key) is not None and number is None:
            return "invalid_hour_coverage"
    if percent is not None and not 0 <= percent <= 100:
        return "invalid_hour_coverage"
    if observed is not None and (observed < 0 or not observed.is_integer()):
        return "invalid_hour_coverage"
    if expected is not None and (expected <= 0 or not expected.is_integer()):
        return "invalid_hour_coverage"
    if observed is not None and expected is not None and observed > expected:
        return "invalid_hour_coverage"
    if observed == 0 and percent is not None and percent > 0:
        return "invalid_hour_coverage"
    if percent is None or observed is None or expected is None:
        return "unknown_hour_coverage"
    return "low_hour_coverage" if percent < 75 else "valid"


def parse_hour(raw: dict, sensor_id: int, station: dict) -> dict:
    """Use the interval START for local day/hour, not the time-ending label."""
    parameter = raw.get("parameter") or {}
    if parameter.get("name", "").lower() != "pm25":
        raise ValueError(f"Sensor {sensor_id}: unexpected pollutant {parameter.get('name')!r}")
    unit = parameter.get("units")
    if unit not in ("µg/m³", "μg/m³", "ug/m3", "µg/m3", "μg/m3"):
        raise ValueError(f"Sensor {sensor_id}: unrecognized PM2.5 unit {unit!r}; don't mix units")
    period = raw.get("period") or {}
    begin = (period.get("datetimeFrom") or {}).get("utc")
    finish = (period.get("datetimeTo") or {}).get("utc")
    if not begin:
        raise ValueError(f"Sensor {sensor_id}: missing period.datetimeFrom.utc")
    if not finish:
        raise ValueError(f"Sensor {sensor_id}: missing period.datetimeTo.utc")
    t_utc = datetime.fromisoformat(begin.replace("Z", "+00:00"))
    end_utc = datetime.fromisoformat(finish.replace("Z", "+00:00"))
    if t_utc.tzinfo is None or end_utc.tzinfo is None:
        raise ValueError("OpenAQ returned a timezone-naive timestamp")
    t_utc = t_utc.astimezone(timezone.utc)
    end_utc = end_utc.astimezone(timezone.utc)
    if end_utc - t_utc != timedelta(hours=1):
        raise ValueError("Expected a one-hour OpenAQ aggregate interval")
    # Preserve unique UTC instants even during autumn DST repeated local hours.
    t_local = t_utc.astimezone(ZoneInfo(station["timezone"]))
    coverage = raw.get("coverage") or {}
    value = numeric(raw.get("value"))
    flagged = (raw.get("flagInfo") or {}).get("hasFlags")
    percent = numeric(coverage.get("percentCoverage"))
    if value is None:
        status = "missing_value"
    elif value < 0:
        status = "negative_value"
    elif flagged is True:
        status = "api_flagged"
    elif flagged is not False:
        status = "unknown_flag"
    else:
        status = coverage_status(coverage)
    return {
        "sensor_id": sensor_id, "location_name": station["location_name"],
        "datetime_utc": t_utc.isoformat(), "datetime_local": t_local.isoformat(),
        "interval_end_utc": end_utc.isoformat(),
        "date_local": t_local.date().isoformat(), "hour_local": t_local.hour,
        "pm25": value, "unit": "µg/m³", "has_flags": flagged,
        "observed_count": coverage.get("observedCount"),
        "expected_count": coverage.get("expectedCount"),
        "percent_coverage": percent, "quality_status": status,
    }


def get_json(session: requests.Session, sensor: int, params: dict, min_interval: float) -> dict:
    url = f"{API}/sensors/{sensor}/hours"
    for attempt in range(5):
        try:
            response = session.get(url, params=params, timeout=(10, 60))
        except (requests.Timeout, requests.ConnectionError):
            if attempt == 4:
                raise
            time.sleep(min(20, 2 ** attempt + 1))
            continue
        if response.status_code == 200:
            payload = response.json()
            if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
                raise RuntimeError("OpenAQ returned a response without a results array")
            return payload
        if response.status_code not in (408, 429, 500, 502, 503, 504) or attempt == 4:
            response.raise_for_status()
        retry = response.headers.get("Retry-After", "")
        delay = min(60., float(retry)) if retry.isdecimal() else min(30., 3 * 2 ** attempt)
        print(f"HTTP {response.status_code} for sensor {sensor}: retry in {delay:g}s")
        time.sleep(max(delay, min_interval))
    raise RuntimeError("Exhausted OpenAQ retries")


def month_windows(start: date, end: date):
    """Cut multi-month requests into monthly chunks to reduce API timeouts."""
    cursor = start
    while cursor <= end:
        last = date(cursor.year, cursor.month, calendar.monthrange(cursor.year, cursor.month)[1])
        chunk_end = min(last, end)
        yield cursor, chunk_end
        cursor = chunk_end + timedelta(days=1)


def collect(sensors, start: date, end: date, output: Path, raw_dir: Path, pause=1.1):
    if start > end:
        raise ValueError("start must be on/before end")
    metadata = sensors_metadata()
    for sid in sensors:
        if sid not in metadata:
            raise ValueError(f"Sensor {sid} absent from team selected_stations.csv")
    load_dotenv(ROOT / ".env")
    key = os.getenv("OPENAQ_API_KEY", "").strip()
    if not key or key.lower() in {"your_key_here", "your_actual_api_key"}:
        raise RuntimeError("OPENAQ_API_KEY missing from local .env (do not send or commit it)")

    session = requests.Session()
    session.headers.update({"X-API-Key": key, "Accept": "application/json"})
    raw_dir.mkdir(parents=True, exist_ok=True)
    found = {}
    for sid in sensors:
        station = metadata[sid]
        zone = ZoneInfo(station["timezone"])
        sensor_count = 0
        for a, b in month_windows(start, end):
            # The hour interval's start determines its local date.
            begin_local = datetime(a.year, a.month, a.day, tzinfo=zone)
            day_after = b + timedelta(days=1)
            end_local = datetime(day_after.year, day_after.month, day_after.day, tzinfo=zone)
            begin_utc = begin_local.astimezone(timezone.utc)
            end_utc = end_local.astimezone(timezone.utc)
            for page in range(1, 101):
                params = {
                    "datetime_from": begin_utc.isoformat(),
                    "datetime_to": end_utc.isoformat(),
                    "limit": LIMIT,
                    "page": page,
                }
                payload = get_json(session, sid, params, pause)
                # Save unchanged API JSON for provenance; never save the API key or headers.
                raw_path = raw_dir / f"hours_{sid}_{a}_{b}_page_{page}.json"
                raw_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
                results = payload["results"]
                for raw in results:
                    row = parse_hour(raw, sid, station)
                    instant = datetime.fromisoformat(row["datetime_utc"])
                    if not begin_utc <= instant < end_utc:
                        continue
                    unique_key = (sid, instant)
                    if unique_key in found and found[unique_key] != row:
                        raise ValueError(f"Conflicting API records for sensor and time {unique_key}")
                    found[unique_key] = row
                    sensor_count += 1
                print(f"{station['location_name']} [{sid}] {a}–{b}: page {page} → {len(results)} rows")
                if len(results) < LIMIT:
                    break
                time.sleep(pause)
            else:
                raise RuntimeError(f"More than 100 pages for {sid}, {a}–{b}; refusing partial output")
            time.sleep(pause)
        print(f"  → {station['location_name']}: {sensor_count} received rows before deduplication")
    if not found:
        raise RuntimeError("No hourly data returned. Output was not overwritten.")

    records = [found[k] for k in sorted(found)]
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(output.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, FIELDS)
        w.writeheader()
        w.writerows(records)
    temporary.replace(output)

    counts = {str(s): {"station": metadata[s]["location_name"], "records": sum(r["sensor_id"] == s for r in records)} for s in sensors}
    manifest = {
        "source": "OpenAQ API v3 /sensors/{sensor_id}/hours", "downloaded_at_utc": datetime.now(timezone.utc).isoformat(),
        "date_from_local": start.isoformat(), "date_to_local_inclusive": end.isoformat(),
        "timezone": "America/Chicago", "rows": len(records), "by_sensor": counts,
        "quality_status_counts": dict(Counter(r["quality_status"] for r in records)),
        "note": "API hourly means; no gap filling. Daily project data and SQLite remain unchanged.",
    }
    output.with_name(output.stem + "_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Saved {len(records):,} hourly rows: {output}")
    print(f"Quality counts: {manifest['quality_status_counts']}")
    print("Team daily data, cleaning outputs and SQL database were not modified.")
    return records


def main():
    p = argparse.ArgumentParser(description="Fetch hourly PM2.5 in a separate dashboard-only dataset")
    p.add_argument("--sensors", type=int, nargs="+", default=DEFAULT_SENSORS)
    p.add_argument("--start", type=date.fromisoformat, default=date(2025, 12, 1))
    p.add_argument("--end", type=date.fromisoformat, default=date(2026, 2, 28))
    p.add_argument("--output", type=Path, default=ROOT / "data/hourly/hourly_pm25.csv")
    p.add_argument("--raw-dir", type=Path, default=ROOT / "data/hourly/raw")
    p.add_argument("--pause", type=float, default=1.1, help="Minimum seconds between page requests")
    args = p.parse_args()
    if args.pause < 1:
        p.error("--pause must be at least 1 second")
    collect(args.sensors, args.start, args.end, args.output, args.raw_dir, args.pause)


if __name__ == "__main__":
    main()
