"""Synthetic panels exercise the hourly/daily boundary without local downloads."""

import csv
import importlib.util
import io
from pathlib import Path
import unittest

import pandas as pd

from chicago_air_quality.hourly_analysis import FIELDS, reconcile

spec = importlib.util.spec_from_file_location(
    "loader", Path(__file__).resolve().parents[1] / "scripts/load_hourly_database.py")
loader = importlib.util.module_from_spec(spec)
spec.loader.exec_module(loader)


class HourlyAnalysisTests(unittest.TestCase):
    def panel(self, date="2026-02-15"):
        midnight = pd.Timestamp(date, tz="America/Chicago")
        times = pd.date_range(midnight, midnight + pd.DateOffset(days=1),
                              freq="h", inclusive="left")
        source = io.StringIO()
        writer = csv.writer(source)
        writer.writerow(FIELDS)
        daily = []
        stations = {1: "A", 2: "B"}
        for sid, name in stations.items():
            for local in times:
                utc = local.tz_convert("UTC")
                writer.writerow([sid, utc.isoformat(), (utc + pd.Timedelta(hours=1)).isoformat(),
                                 date, local.hour, sid, "µg/m³", False, 1, 1, 100, "valid", name])
            daily.append(dict(sensor_id=sid, location_name=name, date_local=date, pm25=sid,
                              unit="µg/m³", observed_count=len(times), expected_count=len(times),
                              percent_coverage=100, run_id="one"))
        self.args = dict(stations=stations, start=date, end=date)
        self.daily = pd.DataFrame(daily)
        self.rows = loader.parse_source(source.getvalue().encode())

    def setUp(self):
        self.panel()

    def audit(self):
        return reconcile(self.rows, self.daily, **self.args)

    def test_shared_gap_counts_once_on_calendar(self):
        self.rows = [r for r in self.rows if r[4] != 3]
        self.daily["observed_count"], self.daily["percent_coverage"] = 23, 96
        panel = self.audit()
        self.assertEqual((len(panel.hours), len(panel.missing), panel.aligned_hours), (46, 2, 23))

    def test_chicago_dst_days(self):
        for day, n in [("2026-03-08", 23), ("2026-11-01", 25)]:
            self.panel(day)
            self.assertEqual(self.audit().aligned_hours, n)

    def test_missing_whole_station_day(self):
        self.rows = self.rows[:24]
        with self.assertRaisesRegex(ValueError, "Hour count mismatch"):
            self.audit()

    def test_duplicate_replacing_missing_hour(self):
        self.rows[1] = self.rows[0]
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            self.audit()

    def test_metadata_mismatch(self):
        self.rows[0] = self.rows[0][:-1] + ("B",)
        with self.assertRaisesRegex(ValueError, "metadata"):
            self.audit()

    def test_mean_tolerance_boundary(self):
        self.daily["pm25"] = self.daily.pm25 + 0.05
        self.audit()
        self.daily.loc[0, "pm25"] = 1.051
        with self.assertRaisesRegex(ValueError, "Daily mean"):
            self.audit()

    def test_nonvalid_observation(self):
        self.rows[0] = self.rows[0][:-2] + ("api_flagged", "A")
        with self.assertRaisesRegex(ValueError, "valid hours"):
            self.audit()
