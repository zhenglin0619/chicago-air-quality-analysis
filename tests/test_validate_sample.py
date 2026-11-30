"""Focused regressions for local-day assignment, coverage and safe retries."""

from copy import deepcopy
from datetime import date
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from chicago_air_quality.collection.sample import Client, day_bounds, normalize, retry_delay, summarize

STATION = {"location_id": 424, "location_name": "CHI_COM", "sensor_id": 2933, "unit": "µg/m³"}


def daily():
    return {"value": 0.0, "parameter": {"name": "pm25", "units": "µg/m³"},
            "period": {"interval": "24:00:00",
                       "datetimeFrom": {"utc": "2026-11-02T06:00:00Z", "local": "2026-11-02T00:00:00-06:00"},
                       "datetimeTo": {"utc": "2026-11-03T06:00:00Z", "local": "2026-11-03T00:00:00-06:00"}},
            "coverage": {"expectedCount": 24, "observedCount": 24, "percentComplete": 100, "percentCoverage": 100},
            "summary": {"min": 0, "max": 1}, "flagInfo": {"hasFlags": False}}


class DailyChecks(unittest.TestCase):
    def test_period_start_assigns_local_day_and_preserves_zero(self):
        row = normalize(daily(), STATION)
        self.assertEqual(row["date_local"], "2026-11-02")
        self.assertEqual(row["pm25"], 0)
        self.assertEqual(row["review_reasons"], "")

    def test_fall_back_day_is_25_hours_despite_api_100_percent(self):
        payload = daily()
        payload["period"]["datetimeFrom"] = {"utc": "2026-11-01T05:00:00Z", "local": "2026-11-01T00:00:00-05:00"}
        payload["period"]["datetimeTo"] = {"utc": "2026-11-02T06:00:00Z", "local": "2026-11-02T00:00:00-06:00"}
        row = normalize(payload, STATION)
        self.assertEqual(row["local_day_hours"], 25)
        self.assertEqual(row["coverage_percentComplete"], 100)
        self.assertEqual(row["coverage_status"], "inconsistent")
        self.assertIn("coverage_inconsistent", row["review_reasons"])

    def test_spring_forward_day_is_23_hours(self):
        self.assertEqual(day_bounds(date(2026, 3, 8))[2], 23)

    def test_null_value_and_unknown_coverage_are_not_zero_or_complete(self):
        payload = daily()
        payload["value"], payload["coverage"] = None, None
        row = normalize(payload, STATION)
        self.assertIsNone(row["pm25"])
        self.assertEqual(row["coverage_status"], "unknown")
        self.assertIn("missing_value", row["review_reasons"])

    def test_partial_coverage_flags_and_negative_contributors(self):
        payload = daily()
        payload["coverage"].update(observedCount=18, percentComplete=75, percentCoverage=75)
        payload["flagInfo"]["hasFlags"] = True
        payload["summary"]["min"] = -9.9
        row = normalize(payload, STATION)
        self.assertEqual(row["coverage_status"], "partial")
        self.assertIn("api_flagged", row["review_reasons"])
        self.assertIn("negative_contributing_value", row["review_reasons"])

    def test_unit_mismatch_is_reviewed(self):
        payload = daily()
        payload["parameter"]["units"] = "ppm"
        self.assertIn("parameter_or_unit_mismatch", normalize(payload, STATION)["review_reasons"])

    def test_duplicate_dates_and_missing_dates_are_explicit(self):
        row = normalize(daily(), STATION)
        rows = [row, deepcopy(row)]
        result = summarize(rows, [STATION], date(2026, 11, 1), date(2026, 11, 3))[0]
        self.assertEqual(result["distinct_dates"], 1)
        self.assertEqual(result["missing_dates"], ["2026-11-01", "2026-11-03"])
        self.assertEqual(result["duplicate_dates"], ["2026-11-02"])
        self.assertEqual(result["dates_passing_basic_checks"], [])
        self.assertEqual(len(rows), 2)


class RequestChecks(unittest.TestCase):
    def test_long_server_wait_stops_instead_of_retrying_early(self):
        with self.assertRaises(RuntimeError):
            retry_delay({"Retry-After": "3600"}, 0)
        self.assertGreaterEqual(retry_delay({"x-ratelimit-reset": "60"}, 0), 60)

    @patch.dict("os.environ", {"OPENAQ_API_KEY": "test-only"})
    @patch("chicago_air_quality.api.time.sleep")
    def test_authentication_error_is_not_retried(self, sleep):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "raw").mkdir()
            client = Client(root)
            response = Mock(status_code=401, content=b'{"detail":"Invalid credentials"}')
            client.session.get = Mock(return_value=response)
            with self.assertRaisesRegex(RuntimeError, "HTTP 401"):
                client.get("/sensors/1", "sensor_1")
            self.assertEqual(client.session.get.call_count, 1)
            self.assertNotIn("test-only", (root / "requests.json").read_text())

    @patch.dict("os.environ", {"OPENAQ_API_KEY": "test-only"})
    @patch("chicago_air_quality.api.time.sleep")
    def test_transient_error_has_bounded_retries(self, sleep):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "raw").mkdir()
            client = Client(root)
            response = Mock(status_code=503, content=b'{}', headers={})
            client.session.get = Mock(return_value=response)
            with self.assertRaisesRegex(RuntimeError, "HTTP 503"):
                client.get("/sensors/1", "sensor_1")
            self.assertEqual(client.session.get.call_count, 4)


if __name__ == "__main__":
    unittest.main()
