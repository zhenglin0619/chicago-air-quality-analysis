"""HTTP request safeguards and evidence-aware replay client.

The legacy daily exporter and evidence collector retain their existing retry
policies; this structural migration does not change either policy.
"""
import hashlib
import json
import os
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import requests

BASE = "https://api.openaq.org/v3"
UTC = timezone.utc
MAX_RETRIES = 3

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


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
                    encoding="utf-8")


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
        self.previous = json.loads((replay / "requests.json").read_text(encoding="utf-8")) if replay else {}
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
