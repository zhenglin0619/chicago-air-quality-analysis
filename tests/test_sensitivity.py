"""Synthetic cases keep these checks independent of published results."""

import unittest

import pandas as pd

from chicago_air_quality.sensitivity import (
    block_intervals, build_samples, lag_diagnostics, pair_correlations,
    paired_summary, peak_dates, station_rankings,
)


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

    def test_tied_ranks_and_zero_denominator(self):
        self.data["pm25"] = 0
        table = station_rankings(build_samples(self.data, **self.options))
        self.assertEqual(table.baseline_rank.tolist(), [1.5, 1.5])
        self.assertTrue(table["pct_change"].isna().all())

    def test_pair_and_all_stations_use_different_dates(self):
        third = self.data.iloc[[1, 3]].copy()
        third["location_name"], third["sensor_id"] = "C", 3
        third.loc[3, ["observed_count", "percent_coverage"]] = [23, 96]
        self.options["stations"][3] = "C"
        samples = build_samples(pd.concat([self.data, third]), **self.options)
        table = paired_summary(samples, "A", "B")
        self.assertEqual(table.loc["matched", "days"], 0)
        self.assertEqual(table.loc["pair_full", "mean_gap"], -2)
        self.assertEqual(table.loc["other_only_incomplete", "days"], 1)
        self.assertEqual(table.loc["either_incomplete", "days"], 1)
        with self.assertRaises(ValueError):
            block_intervals(samples, "A", "B", block_days=1)

    def test_pair_direction_and_identity(self):
        samples = build_samples(self.data, **self.options)
        self.assertEqual(paired_summary(samples, "A", "B").loc["baseline", "mean_gap"], -6)
        self.assertEqual(paired_summary(samples, "B", "A").loc["baseline", "mean_gap"], 6)
        with self.assertRaises(ValueError):
            paired_summary(samples, "A", "A")

    def test_identical_calendars_have_zero_gap_change(self):
        self.data["observed_count"], self.data["percent_coverage"] = 24, 100
        samples = build_samples(self.data, **self.options)
        ci = block_intervals(samples, "A", "B", block_days=1, draws=100)
        self.assertEqual(ci.loc["change_in_gap"].tolist(), [0, 0, 0])

    def test_block_intervals_preserve_nested_masks(self):
        rows = pd.concat([self.data] * 3, ignore_index=True)
        rows["date_local"] = pd.date_range("2026-01-01", periods=6).repeat(2)
        self.options["end"] = "2026-01-06"
        samples = build_samples(rows, **self.options)
        ci = block_intervals(samples, "A", "B", block_days=2, draws=100)
        self.assertEqual(ci.loc["change_in_gap"].tolist(), [4, 4, 4])
        with self.assertRaises(ValueError):
            block_intervals(samples, "A", "B", block_days=6)

    def test_changes_do_not_bridge_excluded_dates(self):
        rows = pd.concat([self.data] * 3, ignore_index=True)
        rows["date_local"] = pd.date_range("2026-01-01", periods=6).repeat(2)
        rows["pm25"] = [1, 2, 2, 4, 9, 1, 6, 2, 8, 6, 11, 12]
        rows["observed_count"], rows["percent_coverage"] = 24, 100
        rows.loc[4, ["observed_count", "percent_coverage"]] = [23, 96]
        self.options["end"] = "2026-01-06"
        result = pair_correlations(build_samples(rows, **self.options)).set_index("policy")
        self.assertEqual(result.n_dates.tolist(), [6, 5, 5])
        self.assertEqual(result.n_consecutive_changes.tolist(), [5, 3, 3])
        self.assertAlmostEqual(result.loc["matched", "pearson_changes"], 1)
        self.assertAlmostEqual(result.loc["matched", "delta_pearson_changes"],
                               1 - result.loc["baseline", "pearson_changes"])

    def test_pair_full_ignores_other_station_gaps(self):
        third = self.data.iloc[[1, 3]].copy()
        third["location_name"], third["sensor_id"] = "C", 3
        self.options["stations"][3] = "C"
        samples = build_samples(pd.concat([self.data, third]), **self.options)
        result = pair_correlations(samples)
        self.assertEqual(len(result), 9)
        bc = result[result.sensor_a.eq(2)]
        self.assertEqual(bc.n_dates.tolist(), [2, 2, 1])
        self.assertAlmostEqual(bc.iloc[0].spearman_levels, 1)

    def test_constant_and_empty_pairs_are_undefined(self):
        self.data["pm25"] = 1
        self.data.loc[2, ["observed_count", "percent_coverage"]] = [18, 75]
        samples = build_samples(self.data, **self.options)
        result = pair_correlations(samples)
        self.assertTrue(result.pearson_levels.isna().all())
        self.assertEqual(result.n_dates.tolist(), [2, 0, 0])
        self.assertEqual(set(peak_dates(samples).policy), {"baseline"})

    def test_peak_ties_and_excluded_maximum(self):
        self.data["pm25"] = [0, 10, 4, 6]
        result = peak_dates(build_samples(self.data, **self.options))
        self.assertEqual(result[result.metric.eq("mean")].value.tolist(), [5, 5, 5])
        self.assertEqual(result[result.metric.eq("range")].value.tolist(), [10, 2])

    def test_lags_preserve_calendar_distance(self):
        rows = pd.concat([self.data] * 3, ignore_index=True)
        rows["date_local"] = pd.date_range("2026-01-01", periods=6).repeat(2)
        rows["pm25"] = [1, 0, 2, 0, 3, 0, 4, 0, 5, 0, 6, 0]
        self.options["end"] = "2026-01-06"
        samples = build_samples(rows, **self.options)
        result = lag_diagnostics(samples, "A", "B", lags=(1, 2, 6))
        self.assertEqual(result.baseline_gap_n.tolist(), [5, 4, 0])
        self.assertEqual(result.matched_gap_n.tolist(), [0, 2, 0])
        self.assertTrue(pd.isna(result.matched_gap_r.iloc[0]))
        self.assertAlmostEqual(result.matched_gap_r.iloc[1], 1)
        self.assertAlmostEqual(result.retained_r.iloc[0], -1)

    def test_constant_retention_and_invalid_lags(self):
        self.data["observed_count"], self.data["percent_coverage"] = 24, 100
        samples = build_samples(self.data, **self.options)
        self.assertTrue(lag_diagnostics(samples, "A", "B").retained_r.isna().all())
        for lag in (0, -1, 1.5, True):
            with self.subTest(lag=lag), self.assertRaises(ValueError):
                lag_diagnostics(samples, "A", "B", lags=(lag,))

    def test_coverage_figure_uses_selected_pair(self):
        from io import BytesIO
        from chicago_air_quality.sensitivity_plot import coverage_figure

        rows = pd.concat([self.data] * 6, ignore_index=True)
        rows["date_local"] = pd.date_range("2026-01-01", periods=12).repeat(2)
        self.options["end"] = "2026-01-12"
        samples = build_samples(rows, **self.options)
        figure = coverage_figure(samples, "B", "A")
        self.assertTrue(any("B minus A" in text.get_text() for text in figure.texts))
        self.assertEqual(len(figure.axes[0].lines), 2)
        output = BytesIO()
        figure.savefig(output, format="png", dpi=72)
        self.assertTrue(output.getvalue().startswith(b"\x89PNG"))
