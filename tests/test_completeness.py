import unittest
import pandas as pd
from chicago_air_quality.completeness import analyze


class CompletenessTests(unittest.TestCase):
    def frame(self):
        return pd.DataFrame({'sensor_id': [1, 2], 'date': ['2026-01-01'] * 2,
            'percent_coverage': [100, 0], 'value': [None, -1], 'has_flags': [False, True]})

    def test_absent_and_failed_sensors_and_missing_months(self):
        monthly, windows, quality = analyze(self.frame(), [1, 2, 3], '2026-01-01', '2026-03-31')
        self.assertEqual(list(monthly.columns), [1, 2, 3])
        self.assertEqual(monthly[3].sum(), 0)
        self.assertEqual(monthly[2].sum(), 0)
        self.assertEqual(len(monthly), 3)
        self.assertEqual(windows.iloc[0].worst_station_pct, 0)
        self.assertEqual(quality.loc[1, 'missing_value'], 1)
        self.assertEqual(quality.loc[2, 'source_flagged'], 1)

    def test_duplicates_rejected(self):
        df = self.frame()
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            analyze(pd.concat([df, df]), [1, 2], '2026-01-01', '2026-03-31')

    def test_partial_month_denominator_and_no_window(self):
        monthly, windows, _ = analyze(self.frame(), [1, 2], '2026-01-01', '2026-01-02')
        self.assertEqual(monthly.iloc[0, 0], 50)
        self.assertTrue(windows.empty)

    def test_empty_input_retains_scope(self):
        monthly, windows, _ = analyze(self.frame().iloc[:0], [1, 2], '2026-01-01', '2026-03-31')
        self.assertEqual(monthly.to_numpy().sum(), 0)
        self.assertEqual(windows.iloc[0].worst_station_pct, 0)

    def test_invalid_scope_and_coverage_rejected(self):
        for threshold in [-1, 101]:
            with self.assertRaises(ValueError):
                analyze(self.frame(), [1, 2], '2026-01-01', '2026-03-31', threshold)
        with self.assertRaises(ValueError):
            analyze(self.frame(), [1], '2026-01-01', '2026-03-31')
        df = self.frame(); df.loc[0, 'percent_coverage'] = 101
        with self.assertRaises(ValueError):
            analyze(df, [1, 2], '2026-01-01', '2026-03-31')
