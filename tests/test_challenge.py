from importlib.util import find_spec
from types import SimpleNamespace
import unittest

import numpy as np
import pandas as pd

if find_spec('sklearn'):
    from hazardwatch.challenge import evaluate, paired, validate_vintage


@unittest.skipUnless(find_spec('sklearn'), 'Requires Phase 4 environment')
class ComparisonTests(unittest.TestCase):
    def setUp(self):
        self.frame = pd.MultiIndex.from_product(
            [pd.date_range('2027-01-01', periods=100),range(33)],
            names=['day','borough']).to_frame(index=False)
        self.frame['actual'] = 1
        self.frame['prediction'] = 0.2

    def test_historical_cannot_promote(self):
        b = self.frame.assign(prediction=0.9)
        data = paired(self.frame,b.iloc[::-1],True,True)
        self.assertIn('Historical evaluation only',evaluate(data,True)[2])
        self.assertEqual(evaluate(data,True,True)[2],[])
        self.assertTrue(evaluate(data.head(33*60),True,True)[2])
        self.assertTrue(evaluate(paired(b,self.frame,True,True),True,True)[2])

    def test_incomparable_inputs(self):
        for frame in (self.frame.iloc[1:],self.frame.assign(actual=0),
                      self.frame.assign(prediction=np.inf),self.frame.assign(prediction=1.1),
                      pd.concat([self.frame,self.frame])):
            with self.assertRaises(ValueError):
                paired(self.frame,frame,True,True)
        gap = self.frame[self.frame.day != pd.Timestamp('2027-01-15')]
        with self.assertRaisesRegex(ValueError,'consecutive'):
            paired(gap,gap,True,True)

    def test_archived_vintage(self):
        model = SimpleNamespace(name='fire',version=1,creation_timestamp=1798761600000,
                                tags={'task':'fire_count','horizon':'next_day','cutoff':'2026-12-31'})
        frame = pd.DataFrame(dict(day=['2027-07-01'],model_uri=['models:/fire/1'],
                                  recorded_utc=['2027-06-30T17:00:00Z']))
        validate_vintage(frame,model,'fire_count')
        for altered in [frame.assign(model_uri='models:/fire/2'),
                        frame.assign(recorded_utc='2027-06-30T17:01:00Z'),
                        frame.assign(recorded_utc='2026-01-01T00:00:00Z')]:
            with self.assertRaises(ValueError):
                validate_vintage(altered,model,'fire_count')

    def test_calibration_regression_blocks_review(self):
        a = self.frame.assign(actual=np.arange(len(self.frame))%2,prediction=0.5)
        b = a.assign(prediction=np.where(a.actual==1,0.8,0.2))
        reasons = evaluate(paired(a,b,True,True),True,True)[2]
        self.assertEqual(reasons,['Calibration error increased'])
