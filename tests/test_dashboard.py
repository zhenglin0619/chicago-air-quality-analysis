"""Dashboard data logic against verified exports generated from the committed raw snapshot.

The exports are rebuilt here (load -> clean at 75% -> analyze) instead of reading
docs/results/, because the CI test container only mounts data/ and tests/.
"""

import importlib.util
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from chicago_air_quality import dashboard_data as dd
from chicago_air_quality.analysis import run
from chicago_air_quality.database import load
from chicago_air_quality.quality import clean

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = ROOT / 'data/samples/2025-12-01_2026-02-28'
SENSORS = [2933, 2070, 2934, 3277, 2087664]


class DashboardDataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        root = Path(cls.temp.name)
        database = root / 'winter.sqlite3'
        load(SNAPSHOT / 'daily_pm25.csv', SNAPSHOT / 'selected_stations.csv', database,
             SENSORS, '2025-12-01', '2026-02-28', 'dashboard test')
        clean(database, SNAPSHOT, SENSORS, '2025-12-01', '2026-02-28', 75)
        cls.results = root / 'analysis'
        run(database, SNAPSHOT, None, cls.results)
        cls.daily = dd.load_daily(cls.results)
        cls.all = dd.filter_daily(cls.daily, dd.STATION_ORDER, '2025-12-01', '2026-02-28', 75)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_unfiltered_view_matches_verified_station_summary(self):
        self.assertEqual(len(self.all), 450)
        ours = dd.station_summary(self.all, 15).set_index('location_name')
        sql = pd.read_csv(self.results / 'station_summary.csv', encoding='utf-8-sig').set_index('location_name')
        np.testing.assert_allclose(ours.loc[sql.index, 'mean'], sql.mean_pm25, rtol=1e-12)
        np.testing.assert_allclose(ours.loc[sql.index, 'median'], sql.median_pm25, rtol=1e-12)

    def test_unfiltered_correlations_match_verified_export(self):
        ours = dd.pair_correlations(self.all)
        sql = pd.read_csv(self.results / 'correlations.csv', encoding='utf-8-sig')
        key = lambda a, b: frozenset((a, b))
        expected = {key(r.station_a, r.station_b): r for r in sql.itertuples()}
        self.assertEqual(len(ours), 10)
        for row in ours.itertuples():
            ref = expected[key(row.station_a, row.station_b)]
            self.assertAlmostEqual(row.r_levels, ref.pearson_levels, places=12)
            self.assertAlmostEqual(row.r_changes, ref.pearson_changes, places=12)
            self.assertEqual((row.n_levels, row.n_changes), (90, 89))

    def test_changes_never_bridge_hidden_days(self):
        strict = dd.filter_daily(self.daily, dd.STATION_ORDER, '2025-12-01', '2026-02-28', 100)
        self.assertEqual(len(strict), 450 - 22)
        corr = dd.pair_correlations(strict)
        self.assertTrue((corr.n_changes < corr.n_levels).all())

    def test_peak_day_and_day_comparison_match_selected_event(self):
        self.assertEqual(dd.peak_day(self.all), pd.Timestamp('2026-02-15'))
        day = dd.day_comparison(self.all, '2026-02-15').set_index('location_name')
        events = (pd.read_csv(self.results / 'event_comparison.csv', encoding='utf-8-sig')
                  .drop_duplicates('sensor_id').set_index('location_name'))
        np.testing.assert_allclose(day.loc[events.index, 'baseline_median'], events.baseline_median, rtol=1e-12)
        np.testing.assert_allclose(day.loc[events.index, 'ratio'], events.ratio_to_baseline, rtol=1e-12)

    def test_too_few_pairs_give_nan_not_a_number(self):
        short = dd.filter_daily(self.daily, ['ALSIP', 'CHI_SP'], '2025-12-01', '2025-12-02', 75)
        corr = dd.pair_correlations(short)
        self.assertTrue(np.isnan(corr.r_levels.iloc[0]))


@unittest.skipUnless(importlib.util.find_spec('streamlit') and (ROOT / dd.DEFAULT_RESULTS / 'daily_values.csv').exists(),
                     'needs streamlit (requirements-dashboard.txt) and the committed docs/results snapshot')
class DashboardAppSmokeTest(unittest.TestCase):
    def test_app_renders_without_exceptions(self):
        from streamlit.testing.v1 import AppTest
        app = AppTest.from_file(str(ROOT / 'dashboard/app.py'), default_timeout=60).run()
        self.assertFalse(app.exception, [e.value for e in app.exception])
        self.assertEqual(app.metric[0].value, '450')
        app.sidebar.slider[1].set_value(100).run()
        self.assertFalse(app.exception, [e.value for e in app.exception])
        self.assertEqual(app.metric[0].value, '428')
