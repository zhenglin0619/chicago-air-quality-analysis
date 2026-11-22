import argparse
import csv
import datetime
import json
import os
import time

import requests


BASE_URL = "https://api.openaq.org/v3/sensors/{sensor_id}/days"

# CHI_COM, ALSIP, CHI_SP, Cicero Liberty, SCHILPRK (AirNow monitors with data since 2016)
DEFAULT_SENSORS = [2933, 2070, 2934, 3277, 2087664]

PAGE_LIMIT = 1000      # max results per page allowed by the API
SLEEP_SECONDS = 1.1    # stay under 60 requests per minute
MAX_RETRIES = 3

FIELDS = ["sensor_id", "date", "datetime_from_utc", "value", "min", "median", "max",
          "observed_hours", "expected_hours", "percent_coverage", "has_flags"]

def log(message):
    with open("logs/measurements.log", "a") as f:
        f.write(message + "\n")

        
def request_with_retry(url, params, headers):
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            response = requests.get(url, params=params, headers=headers, timeout=30)
        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as e:
            wait = 5 * attempt
            print(f"  Network error ({e.__class__.__name__}), retrying in {wait}s "
                  f"(attempt {attempt}/{MAX_RETRIES})")
            time.sleep(wait)
            continue

        if response.status_code == 200:
            return response.json()

        if response.status_code == 429 or response.status_code >= 500:
            wait = 60 if response.status_code == 429 else 5 * attempt
            print(f"  HTTP {response.status_code}, retrying in {wait}s "
                  f"(attempt {attempt}/{MAX_RETRIES})")
            time.sleep(wait)
            continue

        # other errors (e.g. 401 bad key, 404 wrong sensor id): stop immediately
        response.raise_for_status()

    raise RuntimeError(f"Request failed after {MAX_RETRIES} attempts: {url}")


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

        with open(f"data/raw/days_{timestamp}_sensor_{sensor_id}_page_{page}.json", "w") as f:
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


def main():
    parser = argparse.ArgumentParser(description="Fetch daily PM2.5 averages for selected sensors")
    parser.add_argument("--sensors", type=int, nargs="+", default=DEFAULT_SENSORS,
                        help="Sensor IDs from candidate_stations.csv")
    parser.add_argument("--date-from", default="2024-11-01", help="First date, YYYY-MM-DD")
    parser.add_argument("--date-to", default="2026-10-31", help="Last date, YYYY-MM-DD")
    args = parser.parse_args()

    api_key = os.environ.get("OPENAQ_API_KEY")
    if not api_key:
        raise SystemExit("OPENAQ_API_KEY is not set. Check your .env file.")
    headers = {"X-API-Key": api_key}

    os.makedirs("data/raw", exist_ok=True)
    os.makedirs("logs", exist_ok=True)
    timestamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d%H%M%S%f")

    all_rows = []
    for sensor_id in args.sensors:
        all_rows.extend(fetch_sensor(sensor_id, args.date_from, args.date_to, headers, timestamp))

    with open("data/daily_measurements.csv", "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(all_rows)

    print(f"Saved {len(all_rows)} rows to data/daily_measurements.csv")


if __name__ == "__main__":
    main()