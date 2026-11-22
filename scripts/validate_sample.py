"""Validate three candidate sensors over at most seven local calendar days."""

import argparse
from collections import Counter
import csv
from datetime import date, datetime, time as dt_time, timedelta, timezone
from email.utils import parsedate_to_datetime
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import time
from zoneinfo import ZoneInfo

import requests

BASE = "https://api.openaq.org/v3"
SENSORS = (2933, 2934, 12023512)
TZ = ZoneInfo("America/Chicago")
UTC = timezone.utc
COVERAGE_KEYS = ("expectedCount", "observedCount", "expectedInterval",
                 "observedInterval", "percentComplete", "percentCoverage")


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
                    encoding="utf-8")


def write_csv(path, rows, fields):
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def parse_time(value):
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise ValueError("API timestamp has no UTC offset")
    return result


def day_bounds(day):
    start = datetime.combine(day, dt_time(), TZ)
    end = datetime.combine(day + timedelta(days=1), dt_time(), TZ)
    return start, end, (end.astimezone(UTC) - start.astimezone(UTC)).total_seconds() / 3600


def retry_delay(headers, attempt):
    """Respect both Retry-After and OpenAQ reset headers; never truncate a wait."""
    delays = [2 ** attempt]
    for name in ("Retry-After", "x-ratelimit-reset"):
        value = headers.get(name)
        if value is None:
            continue
        try:
            delay = float(value)
            if name == "x-ratelimit-reset" and delay > 1_000_000_000:
                delay -= time.time()
        except ValueError:
            delay = (parsedate_to_datetime(value) - datetime.now(UTC)).total_seconds()
        delays.append(max(0, delay) + 1)
    delay = max(delays)
    if delay > 120:
        raise RuntimeError("API requests a wait over 120 seconds; stop and retry later")
    return delay


class Client:
    def __init__(self, output, replay=None):
        self.output, self.replay = output, replay
        self.records = {}
        self.previous = json.loads((replay / "requests.json").read_text()) if replay else {}
        self.session = requests.Session()
        if not replay:
            key = os.getenv("OPENAQ_API_KEY", "").strip()
            if not key or key == "your_key_here":
                raise ValueError("Set OPENAQ_API_KEY using --env-file .env")
            self.session.headers["X-API-Key"] = key
        self.next_request = 0.0

    def get(self, endpoint, name, params=None):
        params = params or {}
        url = BASE + endpoint
        target = self.output / "raw" / (name + ".json")
        if self.replay:
            record = self.previous[name]
            if record["url"] != url or record["params"] != params or record["status"] != 200:
                raise ValueError("Replay request does not match: " + name)
            raw = (self.replay / "raw" / (name + ".json")).read_bytes()
            if hashlib.sha256(raw).hexdigest() != record["sha256"]:
                raise ValueError("Replay checksum mismatch: " + name)
        else:
            for attempt in range(4):
                time.sleep(max(0, self.next_request - time.monotonic()))
                self.next_request = time.monotonic() + 2.0
                try:
                    response = self.session.get(url, params=params, timeout=(10, 45))
                except (requests.Timeout, requests.ConnectionError):
                    if attempt == 3:
                        raise RuntimeError("Network request failed after four attempts: " + endpoint) from None
                    time.sleep(2 ** attempt)
                    continue
                raw = response.content
                record = {"url": url, "params": params, "status": response.status_code,
                          "retrieved_at_utc": datetime.now(UTC).isoformat(),
                          "sha256": hashlib.sha256(raw).hexdigest()}
                target.write_bytes(raw)
                self.records[name] = record
                write_json(self.output / "requests.json", self.records)
                if response.status_code == 200:
                    break
                if response.status_code not in (408, 429, 500, 502, 503, 504) or attempt == 3:
                    raise RuntimeError(f"HTTP {response.status_code} for {endpoint}; see saved response")
                headers = response.headers
                delay = retry_delay(headers, attempt)
                if response.status_code == 429 and not any(
                        headers.get(k) for k in ("Retry-After", "x-ratelimit-reset")):
                    raise RuntimeError("HTTP 429 without reset guidance; stop and retry later")
                print(f"HTTP {response.status_code}; retry after {delay:.0f}s", flush=True)
                time.sleep(delay)
        target.write_bytes(raw)
        self.records[name] = record
        write_json(self.output / "requests.json", self.records)
        body = json.loads(raw)
        if not isinstance(body, dict) or not isinstance(body.get("results"), list):
            raise ValueError("API response has no results list: " + name)
        return body["results"]


def single_result(results, expected_id):
    if len(results) != 1 or results[0].get("id") != expected_id:
        raise ValueError(f"Expected exactly one metadata record for {expected_id}")
    return results[0]


def normalize(record, station):
    period, coverage = record.get("period") or {}, record.get("coverage") or {}
    start_utc = parse_time(period["datetimeFrom"]["utc"])
    end_utc = parse_time(period["datetimeTo"]["utc"])
    local_day = start_utc.astimezone(TZ).date()
    start, end, hours = day_bounds(local_day)
    reasons = []
    if start_utc != start or end_utc != end:
        reasons.append("period_not_local_calendar_day")
    for key, expected in (("datetimeFrom", start_utc), ("datetimeTo", end_utc)):
        local_text = period[key].get("local")
        if local_text is None or parse_time(local_text).isoformat() != expected.astimezone(TZ).isoformat():
            reasons.append("local_utc_timestamp_mismatch")
    expected_count, observed = coverage.get("expectedCount"), coverage.get("observedCount")
    percentages = [coverage.get("percentComplete"), coverage.get("percentCoverage")]
    if any(x is None for x in [expected_count, observed, *percentages]):
        coverage_status = "unknown"
    elif (expected_count != hours or observed < 0 or observed > expected_count
          or any(not 0 <= x <= 100 for x in percentages)):
        coverage_status = "inconsistent"
    elif observed == expected_count and all(x == 100 for x in percentages):
        coverage_status = "full"
    else:
        coverage_status = "partial"
    if coverage_status != "full":
        reasons.append("coverage_" + coverage_status)
    parameter = record.get("parameter") or {}
    if parameter.get("name") != "pm25" or parameter.get("units") != station["unit"]:
        reasons.append("parameter_or_unit_mismatch")
    value = record.get("value")
    if value is None:
        reasons.append("missing_value")
    elif not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        reasons.append("invalid_or_negative_value")
    minimum = (record.get("summary") or {}).get("min")
    if minimum is not None and minimum < 0:
        reasons.append("negative_contributing_value")
    flags = (record.get("flagInfo") or {}).get("hasFlags")
    if flags is not False:
        reasons.append("api_flagged" if flags is True else "api_flags_unknown")
    result = {"location_id": station["location_id"], "location_name": station["location_name"],
              "sensor_id": station["sensor_id"], "date_local": local_day.isoformat(),
              "pm25": value, "unit": parameter.get("units"), "timezone": "America/Chicago",
              "period_from_utc": period["datetimeFrom"]["utc"],
              "period_to_utc": period["datetimeTo"]["utc"],
              "period_from_local": period["datetimeFrom"].get("local"),
              "period_to_local": period["datetimeTo"].get("local"),
              "api_period_interval": period.get("interval"), "local_day_hours": hours}
    result.update({"coverage_" + key: coverage.get(key) for key in COVERAGE_KEYS})
    for key in ("datetimeFrom", "datetimeTo"):
        for zone in ("utc", "local"):
            result[f"coverage_{key}_{zone}"] = (coverage.get(key) or {}).get(zone)
    result.update({"summary_min": minimum, "summary_max": (record.get("summary") or {}).get("max"),
                   "has_flags": flags, "coverage_status": coverage_status,
                   "review_reasons": ";".join(sorted(set(reasons)))})
    return result


DAILY_FIELDS = ["location_id", "location_name", "sensor_id", "date_local", "pm25", "unit",
                "timezone", "period_from_utc", "period_to_utc", "period_from_local", "period_to_local",
                "api_period_interval", "local_day_hours"] + ["coverage_" + k for k in COVERAGE_KEYS] + [
    f"coverage_{k}_{z}" for k in ("datetimeFrom", "datetimeTo") for z in ("utc", "local")] + [
    "summary_min", "summary_max", "has_flags", "coverage_status", "review_reasons"]


def summarize(rows, stations, start, end):
    dates = {(start + timedelta(days=i)).isoformat() for i in range((end - start).days + 1)}
    output = []
    for station in stations:
        selected = [r for r in rows if r["sensor_id"] == station["sensor_id"]]
        counts = Counter(r["date_local"] for r in selected)
        duplicates = sorted(d for d, n in counts.items() if n > 1)
        # Preserve duplicate rows, but prevent them from passing the review.
        for row in selected:
            if row["date_local"] in duplicates:
                row["review_reasons"] = ";".join(filter(None, [row["review_reasons"], "duplicate_sensor_date"]))
        output.append({"location_name": station["location_name"], "sensor_id": station["sensor_id"],
                       "rows": len(selected), "distinct_dates": len(counts),
                       "missing_dates": sorted(dates - counts.keys()), "duplicate_dates": duplicates,
                       "units": sorted({r["unit"] for r in selected if r["unit"]}),
                       "full_coverage_dates": sorted({r["date_local"] for r in selected if r["coverage_status"] == "full"}),
                       "dates_passing_basic_checks": sorted({r["date_local"] for r in selected if not r["review_reasons"]}),
                       "review": [{"date": r["date_local"], "reasons": r["review_reasons"]}
                                  for r in selected if r["review_reasons"]]})
    return output


def run(args, sensors=SENSORS, max_days=7, output_root="data/raw/sample_validation", strict_scope=False):
    start, end = date.fromisoformat(args.start), date.fromisoformat(args.end)
    if not 0 <= (end - start).days < max_days:
        raise ValueError(f"This collector supports one to {max_days} days only")
    if args.replay:
        manifest = json.loads((args.replay / "manifest.json").read_text(encoding="utf-8"))
        if [args.start, args.end] != [manifest["start"], manifest["end"]]:
            raise ValueError("Replay date range differs from saved run")
        candidates = manifest["candidates"]
    else:
        with args.candidates.open(encoding="utf-8-sig", newline="") as stream:
            candidates = [r for r in csv.DictReader(stream) if int(r["sensor_id"]) in sensors]
    if len(candidates) != len(sensors) or {int(r["sensor_id"]) for r in candidates} != set(sensors):
        raise ValueError("Candidate CSV must contain each selected sensor exactly once")
    output = args.output_dir or Path(output_root) / datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    output.mkdir(parents=True, exist_ok=False)
    (output / "raw").mkdir()
    write_json(output / "manifest.json", {"start": args.start, "end": args.end,
               "timezone": "America/Chicago", "candidates": candidates,
               "created_at_utc": datetime.now(UTC).isoformat(), "mode": "replay" if args.replay else "live",
               "daily_endpoint": "/v3/sensors/{sensor_id}/days",
               "completeness_rule": "Full hourly count for actual local day, both API percentages 100; not a regulatory validity claim"})
    client = Client(output, args.replay)
    stations, rows, coordinates = [], [], set()
    for candidate in candidates:
        lid, sid = int(candidate["location_id"]), int(candidate["sensor_id"])
        location = single_result(client.get(f"/locations/{lid}", f"location_{lid}"), lid)
        sensor = single_result(client.get(f"/sensors/{sid}", f"sensor_{sid}"), sid)
        parameter = sensor["parameter"]
        linked = [s for s in location.get("sensors", []) if s["id"] == sid]
        if (len(linked) != 1 or linked[0]["parameter"] != parameter
                or parameter.get("name") != "pm25" or parameter.get("units") != "µg/m³"):
            raise ValueError(f"Sensor {sid} metadata or location membership mismatch")
        if location["timezone"] != "America/Chicago" or location.get("isMobile") is not False:
            raise ValueError("Pilot requires stationary Chicago-timezone locations")
        if location["name"] != candidate["location_name"] or location["provider"]["name"] != "AirNow":
            raise ValueError("Candidate name/provider changed; inspect metadata before proceeding")
        coord = tuple(float(location["coordinates"][k]) for k in ("latitude", "longitude"))
        if any(abs(coord[i] - float(candidate[k])) > 0.0001 for i, k in enumerate(("latitude", "longitude"))):
            raise ValueError("Candidate coordinates changed; inspect metadata")
        if coord in coordinates:
            raise ValueError("Pilot includes colocated stations")
        coordinates.add(coord)
        station = {"location_id": lid, "location_name": location["name"], "sensor_id": sid,
                   "parameter": parameter["name"], "unit": parameter["units"],
                   "latitude": coord[0], "longitude": coord[1], "timezone": location["timezone"],
                   "provider": location["provider"]["name"], "is_monitor": location["isMonitor"],
                   "sensor_first_utc": (sensor.get("datetimeFirst") or {}).get("utc"),
                   "sensor_last_utc": (sensor.get("datetimeLast") or {}).get("utc")}
        stations.append(station)
        for page in range(1, 11):
            records = client.get(f"/sensors/{sid}/days", f"days_{sid}_page_{page}",
                                 {"date_from": args.start, "date_to": args.end, "limit": 100, "page": page})
            for record in records:
                row = normalize(record, station)
                if strict_scope and not args.start <= row["date_local"] <= args.end:
                    raise ValueError(f"API returned an out-of-scope local date for sensor {sid}; inspect saved response")
                if args.start <= row["date_local"] <= args.end:
                    rows.append(row)
            if len(records) < 100:
                break
        else:
            raise RuntimeError("Pagination exceeded ten pages; refusing partial results")
        print(f"Verified {station['location_name']} (sensor {sid})", flush=True)
    rows.sort(key=lambda r: (r["sensor_id"], r["date_local"]))
    summary = summarize(rows, stations, start, end)
    write_csv(output / "selected_stations.csv", stations, list(stations[0]))
    write_csv(output / "daily_pm25.csv", rows, DAILY_FIELDS)
    write_json(output / "validation.json", summary)
    for result in summary:
        print(f"{result['location_name']}: {result['distinct_dates']}/{(end - start).days + 1} dates; "
              f"{len(result['dates_passing_basic_checks'])} pass basic checks; "
              f"missing={result['missing_dates']}; review={result['review']}")
    print("Saved to " + str(output))
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", default="2026-11-01")
    parser.add_argument("--end", default="2026-11-07")
    parser.add_argument("--candidates", type=Path, default=Path("data/candidate_stations.csv"))
    parser.add_argument("--output-dir", type=Path, help="New directory only; existing results are never overwritten")
    parser.add_argument("--replay", type=Path, help="Rebuild from a saved run without network or API key")
    args = parser.parse_args()
    try:
        run(args)
    except (ValueError, KeyError, TypeError, OSError, RuntimeError) as exc:
        print(f"Validation stopped: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
