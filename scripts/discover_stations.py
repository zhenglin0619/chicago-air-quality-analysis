import requests
import os
import json
import datetime
import argparse
import csv
import time

try:
    from .fetch_measurements import request_with_retry
except ImportError:
    from fetch_measurements import request_with_retry


def get_station_data(bbox):

    API_KEY = os.environ.get("OPENAQ_API_KEY")
    if not API_KEY or API_KEY.strip() == "your_key_here":
        raise ValueError("Set OPENAQ_API_KEY before discovering stations")
    BASE_URL = "https://api.openaq.org/v3/locations"

    # ensure necessary directories exist
    os.makedirs("data/raw", exist_ok=True)
    os.makedirs("logs", exist_ok=True)

    headers = {"X-API-Key": API_KEY}
    timestamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d%H%M%S%f")
    rows = []

    # collect station data page by page
    for page in range(1, 101):
        params = {
            "bbox": bbox,
            "iso": "US",
            "limit": 100,
            "page": page,
            "order_by": "id"
        }

        data = request_with_retry(BASE_URL, params, headers)

        with open(f"data/raw/stations_{timestamp}_page_{page}.json", "w") as f:
            json.dump(data, f, indent=2)

        if not isinstance(data, dict) or not isinstance(data.get("results"), list):
            raise ValueError("API response has no results list")
        locations = data["results"]
        for location in locations:
            for sensor in location.get("sensors", []):
                parameter = sensor.get("parameter", {})
                if parameter.get("name", "").lower() != "pm25":
                    continue

                rows.append({
                    "location_id": location["id"],
                    "location_name": location.get("name"),
                    "locality": location.get("locality"),
                    "sensor_id": sensor["id"],
                    "parameter": parameter.get("name"),
                    "unit": parameter.get("units"),
                    "timezone": location.get("timezone"),
                    "latitude": (location.get("coordinates") or {}).get("latitude"),
                    "longitude": (location.get("coordinates") or {}).get("longitude"),
                    "is_monitor": location.get("isMonitor"),
                    "provider": (location.get("provider") or {}).get("name"),
                    "location_first_utc": (location.get("datetimeFirst") or {}).get("utc"),
                    "location_last_utc": (location.get("datetimeLast") or {}).get("utc")
                })

        with open("logs/stations.log", "a") as log_file:
            log_file.write(f"{timestamp} - Page {page}: fetched {len(locations)} locations for {bbox}\n")

        print(f"Page {page}: fetched {len(locations)} locations")
        if len(locations) < params["limit"]:
            break
        time.sleep(1.1)

    else:
        raise RuntimeError("Pagination limit reached; refusing incomplete results")

    fields = ["location_id", "location_name", "locality", "sensor_id", "parameter", "unit",
              "timezone", "latitude", "longitude", "is_monitor", "provider",
              "location_first_utc", "location_last_utc"]

    with open("data/candidate_stations.csv", "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    return "Done"


if __name__ == "__main__":
    # parse command-line arguments and call the function with the bbox argument
    parser = argparse.ArgumentParser(description="Find candidate Chicago-area PM2.5 sensors")
    parser.add_argument("-b", "--bbox", type = str, default = "-87.95,41.64,-87.50,42.03",
                        help="Search rectangle: west,south,east,north (includes nearby suburbs by default)")
    
    args = parser.parse_args()
    
    get_station_data(args.bbox)
