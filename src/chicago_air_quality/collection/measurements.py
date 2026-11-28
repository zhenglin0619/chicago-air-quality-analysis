import argparse
import csv
import datetime
import json
import os
import time

import requests

from chicago_air_quality.api import request_with_retry


BASE_URL = "https://api.openaq.org/v3/sensors/{sensor_id}/days"

# CHI_COM, ALSIP, CHI_SP, Cicero Liberty, SCHILPRK (AirNow monitors with data since 2016)
DEFAULT_SENSORS = [2933, 2070, 2934, 3277, 2087664]

PAGE_LIMIT = 1000      # max results per page allowed by the API
SLEEP_SECONDS = 1.1    # stay under 60 requests per minute
MAX_RETRIES = 3

FIELDS = ["sensor_id", "date", "datetime_from_utc", "value", "min", "median", "max",
          "observed_hours", "expected_hours", "percent_coverage", "has_flags"]

def log(message):
    with open("logs/measurements.log", "a", encoding="utf-8") as f:
        f.write(message + "\n")




def parse_day(sensor_id, day):
    period = day.get("period") or {}
    start = period.get("datetimeFrom") or {}
    summary = day.get("summary") or {}
    coverage = day.get("coverage") or {}

    return {
        "sensor_id": sensor_id,
        "date": (start.get("local") or "")[:10],
        "datetime_from_utc": start.get("utc"),
        "value": day.get("value"),
        "min": summary.get("min"),
        "median": summary.get("median"),
        "max": summary.get("max"),
        "observed_hours": coverage.get("observedCount"),
        "expected_hours": coverage.get("expectedCount"),
        "percent_coverage": coverage.get("percentCoverage"),
        "has_flags": (day.get("flagInfo") or {}).get("hasFlags"),
    }


def fetch_sensor(sensor_id, date_from, date_to, headers, timestamp):
    url = BASE_URL.format(sensor_id=sensor_id)
    rows = []

    for page in range(1, 101):
        params = {
            "date_from": date_from,
            "date_to": date_to,
            "limit": PAGE_LIMIT,
            "page": page,
        }
        data = request_with_retry(url, params, headers)

        with open(f"data/raw/days_{timestamp}_sensor_{sensor_id}_page_{page}.json", "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)

        if not isinstance(data, dict) or not isinstance(data.get("results"), list):
            raise ValueError("API response has no results list")
        results = data["results"]
        for day in results:
            rows.append(parse_day(sensor_id, day))

        message = f"Sensor {sensor_id} page {page}: fetched {len(results)} days"
        print(message)
        log(f"{timestamp} - {message} ({date_from} to {date_to})")

        time.sleep(SLEEP_SECONDS)
        if len(results) < PAGE_LIMIT:
            break

    else:
        raise RuntimeError("Pagination limit reached; refusing incomplete results")

    return rows


def collect_measurements(sensors, date_from, date_to, api_key):
    """Fetch selected sensors and publish the legacy daily CSV after success."""
    headers = {"X-API-Key": api_key}

    os.makedirs("data/raw", exist_ok=True)
    os.makedirs("logs", exist_ok=True)
    timestamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d%H%M%S%f")

    all_rows = []
    for sensor_id in sensors:
        all_rows.extend(fetch_sensor(sensor_id, date_from, date_to, headers, timestamp))

    with open("data/daily_measurements.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(all_rows)

    return len(all_rows)
