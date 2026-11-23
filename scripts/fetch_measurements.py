"""Command-line entry point; implementation lives in chicago_air_quality."""
import argparse
import os

from chicago_air_quality.collection.measurements import DEFAULT_SENSORS, collect_measurements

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
    count = collect_measurements(args.sensors, args.date_from, args.date_to, api_key)
    print(f"Saved {count} rows to data/daily_measurements.csv")

if __name__ == "__main__":
    main()
