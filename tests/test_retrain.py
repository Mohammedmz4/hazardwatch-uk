import unittest
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np
import pandas as pd

if find_spec('sklearn'):
    from hazardwatch.retrain import BASE, BOROUGHS, DAY, TARGETS, plan, run, validate, train_task


@unittest.skipUnless(find_spec('sklearn'), 'Requires Phase 4 environment')
class RetrainingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        days = pd.date_range(end=BASE+29*DAY, periods=400)
        cls.data = pd.MultiIndex.from_product([days,sorted(BOROUGHS)],
                    names=['day','borough']).to_frame(index=False)
        cls.data['holiday'] = 0
        cls.data['population_2021'] = 20000
        cls.data[TARGETS] = np.random.default_rng(42).poisson(1,(len(cls.data),3)).astype(float)

    def test_reporting_delay_and_missing_coverage(self):
        self.assertEqual(plan(self.data,BASE),('TRAIN',BASE+28*DAY,28))
        self.assertEqual(plan(self.data.iloc[:-33],BASE)[0],'WAIT_FOR_DATA')
        gap = self.data.copy()
        gap.loc[gap.day==BASE,TARGETS] = np.nan
        self.assertEqual(plan(validate(gap),BASE)[0],'WAIT_FOR_COVERAGE')
        with self.assertRaises(ValueError):
            plan(self.data,BASE+30*DAY)

    def test_invalid_aggregates(self):
        for frame in [self.data.iloc[1:],self.data.assign(holiday=2),
                      self.data.assign(fires=0.5),self.data.assign(hazmat=np.nan),
                      self.data.replace({'borough':{'CAMDEN':'UNEXPECTED'}})]:
            with self.assertRaises(ValueError):
                validate(frame)

    def test_failure_and_duplicate(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            with patch('hazardwatch.retrain.train_task',side_effect=RuntimeError):
                with self.assertRaises(RuntimeError):
                    run(self.data,root)
            self.assertFalse((root/'checkpoint.txt').exists())
            self.assertFalse(list(root.glob('*/COMPLETE')))
            with patch('hazardwatch.retrain.train_task',return_value={'loss':0.1}) as fit:
                self.assertEqual(run(self.data,root)['decision'],'CHALLENGERS_ONLY')
                self.assertEqual(run(self.data,root)['decision'],'WAIT_FOR_DATA')
                self.assertEqual(fit.call_count,4)

    def test_binary_scoring_and_two_day_cutoff(self):
        with TemporaryDirectory() as folder:
            result = train_task(self.data.iloc[:-33],'flood_event',BASE+28*DAY,Path(folder)/'test.joblib')
            self.assertEqual(result['rows'],924)
            self.assertEqual(result['evaluation_train_end'],str((BASE-DAY).date()))
            self.assertEqual(result['refit_end'],str((BASE+28*DAY).date()))
            self.assertTrue(0<=result['loss']<=1)
