"""Synthetic cases keep these checks independent of published results."""

import unittest

import pandas as pd

from chicago_air_quality.sensitivity import build_samples


class CoverageTests(unittest.TestCase):
    def setUp(self):
        self.options = dict(stations={1: "A", 2: "B"}, start="2026-01-01", end="2026-01-02")
        self.data = pd.DataFrame({
            "sensor_id": [1, 2, 1, 2], "location_name": ["A", "B", "A", "B"],
            "date_local": ["2026-01-01"] * 2 + ["2026-01-02"] * 2,
            "pm25": [0.0, 10, 12, 14], "unit": "µg/m³", "run_id": "r1",
            "observed_count": [23, 24, 24, 24], "expected_count": 24,
            "percent_coverage": [96, 100, 100, 100],
        })

    def test_matched_excludes_the_whole_partial_date(self):
        before = self.data.copy()
        samples = build_samples(self.data, **self.options)
        self.assertEqual(samples.summary().station_days.tolist(), [4, 3, 2])
        self.assertEqual(samples.summary().dates.tolist(), [2, 2, 1])
        self.assertEqual(samples.matched.pm25.tolist(), [12, 14])
        pd.testing.assert_frame_equal(self.data, before)

    def test_missing_station_or_date_is_rejected(self):
        for subset in (self.data.iloc[1:], self.data.iloc[2:], self.data.iloc[::2]):
            with self.assertRaises(ValueError):
                build_samples(subset, **self.options)

    def test_duplicate_cannot_replace_a_missing_key(self):
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            build_samples(self.data.iloc[[0, 0, 2, 3]], **self.options)

    def test_invalid_values_are_rejected(self):
        for field, value in [("run_id", "r2"), ("pm25", float("inf")),
                             ("percent_coverage", 100), ("expected_count", 0),
                             ("unit", "AQI"), ("location_name", "B")]:
            bad = self.data.copy()
            bad.loc[0, field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                build_samples(bad, **self.options)

    def test_no_common_dates(self):
        self.data.loc[2, ["observed_count", "percent_coverage"]] = [18, 75]
        samples = build_samples(self.data, **self.options)
        self.assertTrue(samples.matched.empty)
        self.assertTrue(pd.isna(samples.summary().loc["matched", "mean_pm25"]))
