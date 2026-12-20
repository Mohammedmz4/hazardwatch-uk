import unittest
from importlib.util import find_spec

import numpy as np
import pandas as pd

if find_spec('sklearn'):
    from hazardwatch.experiments import dataset
    from hazardwatch.drift import monitor, period, validate


@unittest.skipUnless(find_spec('sklearn'), 'Requires Phase 4 environment')
class DriftTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        days = pd.date_range('2023-11-01',periods=1095,name='day')
        names = pd.Index([f'B{i:02}' for i in range(33)],name='borough')
        counts = pd.DataFrame(1.,index=days,columns=names)
        f,x = dataset(counts,False,pd.Series(False,index=days),dict.fromkeys(names,5000))
        cls.training = pd.concat([f[['day','borough']],x],axis=1)
        cls.current = period(cls.training,days[-1])

    def test_stable_and_shifted(self):
        scores,history,changes = monitor(self.training,self.current,False)
        self.assertFalse(scores.review.any())
        self.assertTrue((changes==0).all().all())
        self.assertLess(history.end.max(),self.current.day.min())
        spike = self.current.assign(lag2=100)
        flags = monitor(self.training,spike,False)[0].review
        self.assertEqual(flags[flags].index.tolist(),['lag2'])

    def test_saturated_threshold_can_trigger(self):
        training = self.training.copy()
        training['london_week'] = (training.day-training.day.min()).dt.days
        current = period(training,training.day.max())
        row = monitor(training,current,False)[0].loc['london_week']
        self.assertEqual(row.limit,1.)
        self.assertTrue(row.review)

    def test_bad_inputs_fail_closed(self):
        c = self.current
        cases = [c.iloc[1:],pd.concat([c.iloc[1:],c.iloc[-1:]]),c.assign(lag2=np.nan),
                 c.assign(log_population=0),c.assign(weekday_0=1),c.assign(lag14=-1),
                 c.assign(holiday=3),c.drop(columns='mean7'),c.assign(london_week=np.arange(len(c)))]
        for case in cases:
            with self.assertRaises(ValueError):
                validate(case,self.training,False)
        with self.assertRaisesRegex(ValueError,'rates'):
            validate(c.assign(mean_28=1.2),self.training,True)
