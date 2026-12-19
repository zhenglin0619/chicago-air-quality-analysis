"""Exercise the public Daily/Hourly entry point offline with synthetic hourly data."""

import importlib.util
import json
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from chicago_air_quality.database import load
from chicago_air_quality.dashboard_data import DEFAULT_RESULTS


ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = ROOT / 'data/samples/2025-12-01_2026-02-28'
AVAILABLE = (importlib.util.find_spec('streamlit') and importlib.util.find_spec('plotly')
             and (ROOT / 'dashboard/app.py').is_file()
             and (ROOT / DEFAULT_RESULTS / 'daily_values.csv').is_file())

if os.getenv("REQUIRE_DASHBOARD_TESTS") == "1" and not AVAILABLE:
    raise RuntimeError(
        "Dashboard tests require Streamlit, Plotly, "
        "dashboard/app.py and daily_values.csv"
    )


@unittest.skipUnless(AVAILABLE, 'requires dashboard dependencies, app and saved daily exports')
class IntegratedDashboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from streamlit.testing.v1 import AppTest
        cls.AppTest = AppTest
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        folder = Path(cls.temp.name)
        cls.csv = folder / 'hourly.csv'
        cls.database = folder / 'hourly.sqlite3'
        rows = []
        start = datetime(2026, 2, 14, 6, tzinfo=timezone.utc)
        for sensor, station in [(2933, 'CHI_COM'), (2070, 'ALSIP')]:
            for hour in range(48):
                if station == 'CHI_COM' and hour in (3, 27):
                    continue  # Real gaps must stay visible in the charts.
                instant = start + timedelta(hours=hour)
                local = instant.astimezone(ZoneInfo('America/Chicago'))
                flagged = station == 'ALSIP' and hour >= 24
                rows.append(dict(sensor_id=sensor, location_name=station,
                    datetime_utc=instant.isoformat(), datetime_local=local.isoformat(),
                    interval_end_utc=(instant + timedelta(hours=1)).isoformat(),
                    date_local=local.date().isoformat(), hour_local=local.hour,
                    pm25=10. + hour % 24 + (sensor == 2933), unit='µg/m³', has_flags=flagged,
                    observed_count=1, expected_count=1, percent_coverage=100,
                    quality_status='api_flagged' if flagged else 'valid'))
        pd.DataFrame(rows).to_csv(cls.csv, index=False)
        load(SNAPSHOT / 'daily_pm25.csv', SNAPSHOT / 'selected_stations.csv', cls.database,
             [2933, 2070, 2934, 3277, 2087664], '2025-12-01', '2026-02-28',
             'synthetic dashboard hourly regression')
        spec = importlib.util.spec_from_file_location('dashboard_hourly_loader', ROOT / 'scripts/load_hourly_database.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.load(cls.csv, cls.database)

    def app(self, **state):
        app = self.AppTest.from_file(str(ROOT / 'dashboard/app.py'), default_timeout=60)
        for key, value in state.items():
            app.session_state[key] = value
        app.run()
        self.assert_ok(app)
        return app

    def assert_ok(self, app):
        self.assertFalse(app.exception, [(e.value, e.stack_trace) for e in app.exception])

    @staticmethod
    def metric(app, label):
        return next(m.value for m in app.metric if m.label == label)

    def hourly(self, source='CSV', **state):
        return self.app(data_frequency='Hourly', hourly_source=source,
                        hourly_csv=str(self.csv), hourly_database=str(self.database), **state)

    def test_public_demo_uses_only_committed_daily_data(self):
        app = self.AppTest.from_file(str(ROOT / "dashboard/public.py"), default_timeout=60)
        app.session_state["data_frequency"] = "Hourly"
        app.session_state["daily_results"] = "unavailable"
        app.session_state["station_metadata"] = "unavailable"
        app.run()
        self.assert_ok(app)
        self.assertFalse(app.text_input)
        self.assertNotIn("Data frequency", [w.label for w in app.selectbox])
        self.assertEqual(self.metric(app, "Station-days"), "450")
        self.assertEqual(self.metric(app, "Calendar days"), "90")
        app.slider(key="daily_coverage").set_value(100).run()
        self.assert_ok(app)
        self.assertEqual(self.metric(app, "Station-days"), "428")
        self.assertEqual(self.metric(app, "Shared dates · 100%"), "71")
        self.assertFalse(app.text_input)

    def test_study_intro_and_daily_fallback(self):
        app = self.app(data_frequency="Hourly", hourly_source="CSV",
                       hourly_csv=str(self.csv.parent / "missing.csv"))
        self.assertTrue(any("Hourly PM2.5" in item.value for item in app.markdown))
        self.assertTrue(any("five Chicago-area monitors" in item.label for item in app.expander))
        app.button(key="back_to_daily").click().run()
        self.assert_ok(app)
        self.assertEqual(app.selectbox(key="data_frequency").value, "Daily")
        self.assertTrue(any("Daily PM2.5" in item.value for item in app.markdown))
        self.assertEqual(self.metric(app, "Station-days"), "450")

    def test_shared_navigation_and_station_day_units(self):
        daily = self.app()
        hourly = self.hourly()
        for app in (daily, hourly):
            self.assertEqual([tab.label for tab in app.tabs],
                             ["Trends", "Calendar", "Stations", "Events", "Quality & export"])
        self.assertEqual(self.metric(daily, "Calendar days"), "90")
        self.assertEqual(self.metric(hourly, "Station-days"), "3")
        self.assertTrue(any("Calendar days with readings: 2" in item.value for item in hourly.caption))

    def test_station_colors_and_rolling_legend(self):
        def traces(app):
            return json.loads(app.get("plotly_chart")[0].proto.spec)["data"]

        daily = self.app()
        colors = {t["name"]: t["line"]["color"] for t in traces(daily)}
        self.assertEqual(len(traces(daily)), 5)
        daily.checkbox(key="daily_moving").check().run()
        self.assert_ok(daily)
        self.assertEqual(len(traces(daily)), 10)
        self.assertEqual(sum(t.get("showlegend", True) for t in traces(daily)), 5)
        hourly = self.hourly()
        self.assertEqual(hourly.selectbox(key="gallery").value, "24-hour mean profile")
        for t in traces(hourly):
            self.assertEqual(t["line"]["color"], colors[t["name"]])
            self.assertFalse(t["connectgaps"])
        hourly.multiselect[0].set_value(["ALSIP"]).run()
        hourly.selectbox(key="gallery").set_value("Hourly line").run()
        self.assert_ok(hourly)
        self.assertEqual(traces(hourly)[0]["line"]["color"], colors["ALSIP"])

    def test_daily_coverage_filter_updates_station_days(self):
        app = self.app()
        self.assertEqual(self.metric(app, 'Station-days'), '450')

        app.slider(key='daily_coverage').set_value(100).run()
        self.assert_ok(app)

        self.assertEqual(self.metric(app, 'Station-days'), '428')

    def test_shared_dates_and_station_rank_changes(self):
        app = self.app()
        self.assert_ok(app)
        self.assertEqual(self.metric(app, "Highest daily average"), "28.18 µg/m³")
        self.assertEqual(self.metric(app, "Peak date"), "Feb 15, 2026")
        app.slider(key="daily_coverage").set_value(100).run()
        self.assert_ok(app)
        self.assertEqual(self.metric(app, "Shared dates · ≥75%"), "90")
        self.assertEqual(self.metric(app, "Shared dates · 100%"), "71")
        self.assertEqual(self.metric(app, "Complete station-days"), "428")
        ranks = next(t.value for t in app.dataframe if "Rank · ≥75%" in t.value.columns)
        self.assertEqual(ranks["Rank · 100%"].tolist(), [1, 3, 2, 4, 5])
        self.assertEqual(ranks["Station"].tolist()[1:3], ["CHI_COM", "CHI_SP"])
        app.multiselect[0].set_value(["Cicero Liberty"]).run()
        self.assert_ok(app)
        self.assertEqual(self.metric(app, "Shared dates · 100%"), "90")

    def test_missing_selected_station_prevents_shared_event(self):
        app = self.app()
        day = datetime(2025, 12, 2).date()
        app.slider[0].set_value((day, day))
        app.slider(key="daily_coverage").set_value(100).run()
        self.assert_ok(app)
        self.assertEqual(self.metric(app, "Shared dates · ≥75%"), "1")
        self.assertEqual(self.metric(app, "Shared dates · 100%"), "0")
        self.assertTrue(any("No date has readings" in item.value for item in app.info))
        self.assertNotIn("Peak date", [item.label for item in app.metric])

    def test_daily_chart_gallery_and_single_station_selection(self):
        app = self.app()
        self.assertEqual(self.metric(app, 'Station-days'), '450')
        for chart in ('Daily line chart', 'Daily area chart', 'Daily bar chart', 'Scatter plot',
                      'Monthly average bars', 'Box plot', 'Violin plot', 'Histogram',
                      'Station-date heatmap', 'Correlation heatmap', 'Coverage by date'):
            app.selectbox(key='gallery_chart_type').set_value(chart).run()
            self.assert_ok(app)
        app.multiselect[0].set_value(['ALSIP']).run()
        self.assert_ok(app)
        self.assertEqual(self.metric(app, 'Station-days'), '90')

    def test_missing_hourly_source_gives_real_preparation_commands(self):
        missing = str(Path(self.temp.name) / 'missing.csv')
        app = self.app(data_frequency='Hourly', hourly_source='CSV', hourly_csv=missing)
        self.assertTrue(any('not been prepared' in w.value for w in app.warning))
        commands = '\n'.join(c.value for c in app.code)
        self.assertIn('scripts/fetch_hourly_for_dashboard.py', commands)
        self.assertIn('scripts/load_hourly_database.py', commands)
        self.assertNotIn('prepare_dashboard_data.py', commands)

    def test_csv_hourly_gallery_and_station_with_no_valid_days(self):
        app = self.hourly()
        self.assertEqual(self.metric(app, 'Hourly values'), '70')
        for chart in app.selectbox(key="gallery").options:
            app.selectbox(key='gallery').set_value(chart).run()
            self.assert_ok(app)
        self.assertTrue(any('daily_mean_from_hours' in table.value.columns for table in app.dataframe))

    def test_hourly_events_respect_gaps_and_ties(self):
        app = self.hourly()
        self.assertEqual(self.metric(app, "Fully reported hours"), "23")
        self.assertEqual(self.metric(app, "Hours with all stations high"), "3")
        self.assertEqual(self.metric(app, "Longest run"), "3 h")
        app.slider(key="event_percentile").set_value(95).run()
        self.assert_ok(app)
        self.assertEqual(self.metric(app, "Hours with all stations high"), "2")
        app.multiselect[0].set_value(["ALSIP"]).run()
        self.assert_ok(app)
        self.assertEqual(self.metric(app, "Fully reported hours"), "24")
        self.assertTrue(any("No run has both" in item.value for item in app.info))

    def test_hourly_events_keep_absent_station_in_denominator(self):
        app = self.hourly()
        day = datetime(2026, 2, 15).date()
        next(w for w in app.date_input if w.label == "Date range").set_value((day, day)).run()
        self.assert_ok(app)
        self.assertEqual(self.metric(app, "Fully reported hours"), "0")
        self.assertTrue(any("No hour has readings" in item.value for item in app.info))

    def test_hourly_quality_separates_absent_and_filtered_hours(self):
        app = self.hourly()
        self.assertEqual(self.metric(app, "Station-hour coverage"), "72.92%")
        self.assertEqual(self.metric(app, "Missing station-hours"), "2")
        self.assertEqual(self.metric(app, "Filtered station-hours"), "24")
        next(w for w in app.checkbox if w.label == "Apply hourly quality checks").uncheck().run()
        self.assert_ok(app)
        self.assertEqual(self.metric(app, "Station-hour coverage"), "97.92%")
        self.assertEqual(self.metric(app, "Missing station-hours"), "2")
        self.assertEqual(self.metric(app, "Filtered station-hours"), "0")

    def test_zero_threshold_still_requires_a_reading(self):
        app = self.hourly()
        next(w for w in app.slider if w.label.startswith("Min valid hours")).set_value(0).run()
        self.assert_ok(app)
        self.assertEqual(self.metric(app, "Station-days"), "3")
        self.assertEqual(self.metric(app, "Matched station-days"), "3")

    def test_sqlite_source_matches_csv_and_is_read_only(self):
        before = self.database.read_bytes()
        app = self.hourly('SQLite')
        self.assertEqual(self.metric(app, 'Hourly values'), '70')
        self.assertEqual(self.database.read_bytes(), before)

    def test_auto_source_uses_populated_sqlite(self):
        app = self.hourly('Auto')
        self.assertEqual(self.metric(app, 'Hourly values'), '70')
        self.assertTrue(any('SQLite' in c.value for c in app.caption))

    def test_invalid_csv_shows_an_error_without_crashing(self):
        bad = Path(self.temp.name) / 'bad.csv'
        frame = pd.read_csv(self.csv)
        frame.loc[0, 'unit'] = 'ppm'
        frame.to_csv(bad, index=False)
        app = self.app(data_frequency='Hourly', hourly_source='CSV', hourly_csv=str(bad))
        self.assertTrue(any('mass concentration' in e.value for e in app.error))

    def test_missing_quality_status_is_not_assumed_valid(self):
        bad = Path(self.temp.name) / 'unknown.csv'
        pd.read_csv(self.csv).drop(columns='quality_status').to_csv(bad, index=False)
        app = self.app(data_frequency='Hourly', hourly_source='CSV', hourly_csv=str(bad))
        self.assertTrue(any('No usable hourly data' in w.value for w in app.warning))

    def test_auto_falls_back_to_csv_when_database_has_no_hours(self):
        empty = Path(self.temp.name) / 'empty.sqlite3'
        with closing(sqlite3.connect(empty)) as connection:
            connection.execute('CREATE TABLE hourly_measurements (sensor_id INTEGER)')
            connection.commit()
        app = self.app(data_frequency='Hourly', hourly_source='Auto',
                       hourly_csv=str(self.csv), hourly_database=str(empty))
        self.assertEqual(self.metric(app, 'Hourly values'), '70')
        self.assertTrue(any('CSV' in c.value for c in app.caption))


if __name__ == '__main__':
    unittest.main()
