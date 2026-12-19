"""Synthetic panels exercise the hourly/daily boundary without local downloads."""

import csv
import importlib.util
import io
from pathlib import Path
import tempfile
import unittest

import pandas as pd

from chicago_air_quality.hourly_analysis import (
    FIELDS, aligned_means, daily_windows, diurnal_profile, episode_summary, peak_summary,
    aligned_flags, pair_overlap, synchrony_counts,
    reconcile, station_day_peaks, station_episodes, weekday_contrasts,
)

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

    def test_four_pngs_and_no_overwrite(self):
        from chicago_air_quality.hourly_plots import save_figures

        panel = self.audit()
        panel.hours["pm25"] = 12.0 - (panel.hours.hour_local - 12).abs()
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "figures"
            save_figures(panel, output)
            self.assertEqual({p.name for p in output.iterdir()},
                             {"diurnal.png", "peaks.png", "duration.png", "overlap.png"})
            for png in output.iterdir():
                self.assertEqual(png.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")
            with self.assertRaises(FileExistsError):
                save_figures(panel, output)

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

    def test_clock_profile_excludes_partial_hours_without_filling(self):
        self.rows.pop(3)
        self.daily.loc[0, ["observed_count", "percent_coverage"]] = [23, 96]
        panel = self.audit()
        profile = diurnal_profile(panel)
        self.assertEqual(len(profile), 24)
        self.assertEqual(profile.dates.sum(), 23)
        self.assertEqual(profile.loc[3, "dates"], 0)
        self.assertTrue(pd.isna(profile.loc[3, "mean_pm25"]))
        self.assertEqual(profile.loc[4, "mean_pm25"], 1.5)
        self.assertTrue(profile.full_mean.isna().all())
        self.assertTrue(profile.without_max.isna().all())

    def test_repeated_clock_hour_counts_once_per_date(self):
        self.panel("2026-11-01")
        panel = self.audit()
        self.assertEqual(len(aligned_means(panel)), 25)
        self.assertEqual(diurnal_profile(panel).loc[1, "full_dates"], 1)
        self.panel("2026-03-08")
        self.assertEqual(diurnal_profile(self.audit()).loc[2, "dates"], 0)

    def test_profile_quantiles_and_removing_one_tied_maximum(self):
        frames, records = [], []
        for day, scale in [("2026-02-15", 1), ("2026-02-16", 3), ("2026-02-17", 3)]:
            self.panel(day)
            self.daily["pm25"] *= scale
            frames.append(self.daily)
            records.extend(r[:5] + (r[5] * scale,) + r[6:] for r in self.rows)
        self.args["start"] = "2026-02-15"
        self.daily, self.rows = pd.concat(frames, ignore_index=True), records
        row = diurnal_profile(self.audit()).loc[9]
        self.assertEqual(row.mean_pm25, 3.5)
        self.assertEqual(row["median"], 4.5)
        self.assertEqual(row.p90, 4.5)
        self.assertEqual(row.without_max, 3.0)
        self.assertEqual(row.full_mean, row.mean_pm25)

    def test_window_requires_all_nine_hours(self):
        self.rows.pop(8)
        self.daily.loc[0, ["observed_count", "percent_coverage"]] = [23, 96]
        self.assertTrue(daily_windows(self.audit()).empty)

    def test_gap_outside_windows_only_affects_full_day_sample(self):
        self.rows.pop(2)
        self.daily.loc[0, ["observed_count", "percent_coverage"]] = [23, 96]
        panel = self.audit()
        row = daily_windows(panel).iloc[0]
        self.assertTrue(row.weekend)
        self.assertEqual(row.morning_gap, 0)
        self.assertTrue(daily_windows(panel, full_days=True).empty)

    def test_windows_use_local_interval_starts(self):
        self.panel("2026-02-16")
        self.rows = [r[:5] + (float(r[4]),) + r[6:] for r in self.rows]
        self.daily["pm25"] = 11.5
        row = daily_windows(self.audit()).iloc[0]
        self.assertFalse(row.weekend)
        self.assertEqual((row.morning, row.afternoon, row.evening), (8, 15, 19))
        self.assertEqual((row.morning_gap, row.evening_gap), (-7, 4))

    def test_unequal_week_sizes_preserve_date_weights(self):
        dates = pd.to_datetime(["2026-02-02", "2026-02-03", "2026-02-08",
                                "2026-02-09", "2026-02-15"])
        days = pd.DataFrame(dict(weekend=dates.dayofweek >= 5, morning_gap=[1, 1, 0, 7, 2],
                                 evening_gap=[2, 2, 2, 2, 2]), index=dates)
        result = weekday_contrasts(days, draws=500)
        self.assertEqual(result.loc["morning_gap", "difference"], 2)
        self.assertEqual(result.loc["morning_gap", "omit_week_min"], 1)
        self.assertEqual(result.loc["morning_gap", "omit_week_max"], 5)
        self.assertEqual(result.loc["evening_gap", "upper"], 0)
        pd.testing.assert_frame_equal(result, weekday_contrasts(days.iloc[::-1], draws=500))
        with self.assertRaisesRegex(ValueError, "two weeks"):
            weekday_contrasts(days.iloc[:3])

    def test_peaks_use_unrounded_means_and_count_dates_once(self):
        self.rows = [r[:5] + (2.0 if r[4] < 12 else 0.0,) + r[6:] for r in self.rows]
        self.daily["pm25"] = 1.04
        days = station_day_peaks(self.audit())
        self.assertEqual(days.peak_gap.tolist(), [1, 1])
        summary = peak_summary(days)
        self.assertEqual(summary.loc["complete", "n_ge_2x"], 2)
        self.assertEqual(summary.loc["complete", "dates_ge_2x"], 1)
        self.assertEqual(summary.loc["partial", "station_days"], 0)

    def test_zero_mean_does_not_create_a_ratio(self):
        self.rows = [r[:5] + (0.0,) + r[6:] for r in self.rows]
        self.daily["pm25"] = 0
        days = station_day_peaks(self.audit())
        self.assertTrue(days.peak_ratio.isna().all())
        self.assertEqual(peak_summary(days).loc["all", "defined_ratios"], 0)

    def test_partial_day_not_mixed_into_complete_peaks(self):
        self.rows.pop(0)
        self.daily.loc[0, ["observed_count", "percent_coverage"]] = [23, 96]
        self.rows[0] = self.rows[0][:5] + (24.0,) + self.rows[0][6:]
        self.daily.loc[0, "pm25"] = 2
        summary = peak_summary(station_day_peaks(self.audit()))
        self.assertEqual(summary.loc["partial", "n_ge_3x"], 1)
        self.assertEqual(summary.loc["complete", "n_ge_3x"], 0)
        self.assertEqual(summary.loc["partial", "median_gap"], 22)

    def test_episode_threshold_ties_and_sensor_separation(self):
        # Constant series equal the sensor-specific threshold at every hour.
        runs = station_episodes(self.audit())
        self.assertEqual(runs.threshold.tolist(), [1, 2])
        self.assertEqual(runs.hours.tolist(), [24, 24])
        self.assertTrue(runs.left_censored.all() and runs.right_censored.all())
        self.assertEqual(episode_summary(runs).loc["bounded", "runs"], 0)

    def test_missing_hour_splits_runs_and_censors_both_sides(self):
        panel = self.audit()
        panel.hours["pm25"] = panel.hours.hour_local.astype(float)
        panel.hours.loc[panel.hours.hour_local.isin([4, 5, 6, 7]), "pm25"] = 99
        panel.hours.drop(index=5, inplace=True)
        runs = station_episodes(panel)
        self.assertEqual(runs.hours.tolist(), [1, 2, 4])
        self.assertEqual(runs.left_censored.tolist(), [False, True, False])
        self.assertEqual(runs.right_censored.tolist(), [True, False, False])
        self.assertEqual(episode_summary(runs).loc["bounded", "station_hours"], 4)

    def test_repeated_local_hour_stays_contiguous_in_utc(self):
        self.panel("2026-11-01")
        panel = self.audit()
        panel.hours["pm25"] = panel.hours.hour_local.astype(float)
        panel.hours.loc[panel.hours.hour_local.eq(1), "pm25"] = 99
        runs = station_episodes(panel, .95)
        self.assertEqual(runs.hours.tolist(), [2, 2])
        self.assertTrue(runs.bounded.all())
        self.assertTrue((runs.end_utc - runs.start_utc).eq(pd.Timedelta(hours=2)).all())

    def test_invalid_episode_quantile(self):
        panel = self.audit()
        for q in (0, 1, -1, float("nan")):
            with self.subTest(q=q), self.assertRaises(ValueError):
                station_episodes(panel, q)

    def test_thresholds_precede_alignment(self):
        self.rows.pop(0)
        self.daily.loc[0, ["observed_count", "percent_coverage"]] = [23, 96]
        panel = self.audit()
        panel.hours["pm25"] = panel.hours.hour_local.astype(float)
        flags = aligned_flags(panel, .5)
        self.assertEqual(len(flags), 23)
        self.assertEqual(flags.sum().tolist(), [12, 12])
        # Full second station has a 25th percentile of 5.75, aligned-only is 6.5.
        self.assertEqual(aligned_flags(panel, .25)[2].sum(), 18)

    def test_synchrony_denominators_and_missing_bins(self):
        flags = pd.DataFrame({1: [True, False, False], 2: [True, False, False]})
        counts = synchrony_counts(flags)
        self.assertEqual(counts.hours.tolist(), [2, 0, 1])
        self.assertTrue(pd.isna(counts.loc[0, "pct_given_any"]))
        self.assertAlmostEqual(counts.loc[2, "pct_all"], 100 / 3)
        self.assertEqual(counts.loc[2, "pct_given_any"], 100)

    def test_lag_direction_and_timestamp_gaps(self):
        times = pd.date_range("2026-01-01", periods=4, freq="h", tz="UTC").delete(2)
        flags = pd.DataFrame({1: [True, False, False], 2: [False, True, False]}, index=times)
        pairs = pair_overlap(flags, (-1, 0, 1)).set_index("lag_hours")
        self.assertEqual(pairs.paired.tolist(), [1, 3, 1])
        self.assertEqual(pairs.loc[1, "jaccard"], 1)
        self.assertEqual(pairs.loc[0, "jaccard"], 0)
        self.assertTrue(pd.isna(pairs.loc[-1, "jaccard"]))

    def test_no_high_hours_and_all_unordered_pairs(self):
        flags = pd.DataFrame(False, index=pd.date_range("2026-01-01", periods=2, freq="h",
                                                       tz="UTC"), columns=range(5))
        self.assertTrue(synchrony_counts(flags).pct_given_any.isna().all())
        pairs = pair_overlap(flags)
        self.assertEqual(len(pairs), 10)
        self.assertTrue(pairs.jaccard.isna().all())
