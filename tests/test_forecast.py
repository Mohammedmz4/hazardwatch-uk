import unittest

import numpy as np
import pandas as pd

from hazardwatch.forecast import MODELS, backtest, features, panel


class ForecastTests(unittest.TestCase):
    def test_zero_and_unknown(self):
        records = pd.DataFrame([('2024-01-01','A',2), ('2024-01-03','B',0)],
                               columns=['day','borough','fires'])
        counts = panel(records)
        self.assertEqual(counts.iloc[0].B, 0)
        self.assertTrue(counts.iloc[1].isna().all())

    def test_complete_history(self):
        days = pd.date_range('2024-01-01', periods=65, name='day')
        counts = pd.DataFrame({'A':np.arange(65, dtype=float)}, index=days)
        counts.columns.name = 'borough'
        counts.iloc[30] = np.nan
        f = features(counts).set_index('day')
        self.assertEqual(f.loc[days[29],'mean_28'], 13.5)
        self.assertEqual(f.loc[days[29],'last_week'], 22)
        self.assertNotIn(days[30], f.index)
        self.assertIn(days[31], f.index)
        self.assertFalse(f.index.isin(days[32:60]).any())
        self.assertIn(days[60], f.index)

    def test_future_and_issue_day_cannot_change_predictions(self):
        days = pd.date_range('2023-01-01', '2025-02-04', name='day')
        counts = pd.DataFrame(np.random.default_rng(42).poisson(2, (len(days), 2)),
                              index=days, columns=pd.Index(['A','B'],name='borough'))
        forecasts = backtest(counts)
        self.assertEqual(forecasts.query("split == 'test'").day.min(), days[-35])
        counts.loc['2025-01-31':] += 10
        changed = backtest(counts)
        before = forecasts.day <= '2025-02-01'
        np.testing.assert_allclose(forecasts.loc[before,MODELS], changed.loc[before,MODELS])

    def test_event_probabilities_and_missing_history(self):
        days = pd.date_range('2023-01-01', '2025-02-04', name='day')
        counts = pd.DataFrame(np.random.default_rng(45).poisson(0.5, (len(days), 2)),
                              index=days, columns=pd.Index(['A','B'],name='borough'))
        counts.loc['2024-12-01'] = np.nan
        result = backtest(counts, binary=True)
        self.assertTrue(result.logistic.between(0, 1).all())
        self.assertFalse(result.day.between('2024-12-03', '2024-12-30').any())
        actual = result.pivot(index='day', columns='borough', values='actual')
        pd.testing.assert_frame_equal(actual, counts.loc[actual.index].gt(0).astype(float))
        expected = counts.iloc[-30:-2].gt(0).mean()
        np.testing.assert_allclose(result.tail(2).mean_28, expected)
