import unittest
from importlib.util import find_spec

import numpy as np
import pandas as pd

if find_spec('sklearn'):
    from hazardwatch.performance import align, assess, score


@unittest.skipUnless(find_spec('sklearn'), 'Requires Phase 4 environment')
class PerformanceTests(unittest.TestCase):
    def setUp(self):
        self.areas = set(range(33))
        keys = pd.MultiIndex.from_product([pd.date_range('2025-01-01',periods=112),
                                           range(33)],names=['day','borough']).to_frame(index=False)
        self.f = keys.assign(prediction=1.,lower=0,upper=2)
        self.y = keys.assign(actual=1)

    def test_unknown_is_pending_and_zero_is_observed(self):
        y = self.y.assign(actual=0.).iloc[:-1]
        frame,days = align(self.f,y,self.areas,False)
        self.assertEqual(len(frame),111*33)
        self.assertEqual(days.pending.iloc[-1],1)
        self.assertEqual(score(frame,False)['mae'],1.)
        frame,days = align(self.f,y.iloc[:0],self.areas,False)
        self.assertEqual(assess(frame,days,False)[0],'PENDING')

    def test_gap_not_bridged(self):
        y = self.y.drop(index=90*33)
        f,days = align(self.f,y,self.areas,False)
        status,_,tables = assess(f,days,False)
        self.assertEqual(status,'PENDING')
        self.assertTrue(pd.isna(tables['daily'].rolling_loss.iloc[-1]))

    def test_stable_then_loss_increase(self):
        self.f['prediction'] = 1.2
        self.assertEqual(assess(*align(self.f,self.y,self.areas,False),False)[0],'CLEAR')
        self.f.loc[self.f.index[-28*33:],'prediction'] = 1.5
        status,stats,details = assess(*align(self.f,self.y,self.areas,False),False)
        self.assertEqual(status,'REVIEW')
        self.assertAlmostEqual(stats['prior_loss'],0.2)
        self.assertAlmostEqual(stats['latest_mae'],0.5)
        self.assertEqual(details['windows'].reasons.iloc[0],'loss increase')

    def test_calibration_and_bounds(self):
        f = self.f.iloc[:28*33].assign(prediction=.75)
        status,stats,_ = assess(*align(f,self.y,self.areas,True),True)
        self.assertEqual(status,'REVIEW')
        self.assertAlmostEqual(stats['brier'],.0625)
        self.assertAlmostEqual(stats['ece'],.25)
        status,stats,_ = assess(*align(f.assign(upper=0),self.y,self.areas,False),False)
        self.assertEqual(status,'REVIEW')
        self.assertEqual(stats['coverage'],0)

    def test_bad_inputs(self):
        for f in [self.f.iloc[1:],self.f.assign(prediction=np.nan),self.f.assign(lower=3)]:
            with self.assertRaises(ValueError):
                align(f,self.y,self.areas,False)
        for y in [self.y.assign(actual=-1),self.y.assign(actual=2),pd.concat([self.y,self.y])]:
            with self.assertRaises(ValueError):
                align(self.f,y,self.areas,True)
