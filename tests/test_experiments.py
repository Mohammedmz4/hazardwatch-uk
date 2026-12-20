import unittest
from importlib.util import find_spec

import numpy as np
import pandas as pd

if find_spec('sklearn'):
    from hazardwatch.experiments import (build, candidates, dataset, infer,
                                         inner_splits, metrics, logit)


@unittest.skipUnless(find_spec('sklearn'), 'Install requirements-phase4.txt')
class NestedEvaluation(unittest.TestCase):
    def test_splits_keep_dates_intact_and_delay_labels(self):
        days = pd.Series(pd.date_range('2024-01-01', periods=400).repeat(3))
        origin = pd.Timestamp('2025-01-01')
        folds = list(inner_splits(days, origin))
        self.assertEqual(len(folds), 3)
        seen = set()
        for train, valid in folds:
            self.assertEqual(len(valid), 180)
            self.assertEqual((days.iloc[valid].min()-days.iloc[train].max()).days, 2)
            self.assertFalse(seen.intersection(valid))
            seen.update(valid)
        self.assertEqual((origin-days.iloc[folds[-1][1]].max()).days, 2)

    def test_no_future_counts(self):
        dates = pd.date_range('2022-11-01', periods=150, name='day')
        counts = pd.DataFrame(np.random.default_rng(5).poisson(1,(150,2)), index=dates,
                              columns=pd.Index(['A','B'], name='borough'))
        calendar = pd.Series(False,index=dates)
        for binary in [False,True]:
            args = (binary,calendar,{'A':500,'B':200})
            f, x = dataset(counts,*args)
            altered = counts.copy()
            altered.iloc[119:] += 20
            _, z = dataset(altered,*args)
            mask = f.day <= dates[120]
            pd.testing.assert_frame_equal(x[mask],z[mask])
            self.assertFalse(x[~mask].equals(z[~mask]))
            for config in candidates(binary):
                fitted = build(config,binary).fit(x[mask],f.actual[mask])
                pred = infer(fitted,x[~mask],binary)
                self.assertTrue(np.isfinite(pred).all() and (pred>=0).all())
                if binary:
                    self.assertTrue((pred<=1).all())

    def test_scoring(self):
        y = np.array([0.,1.])
        self.assertAlmostEqual(metrics(y,np.array([.25,.75]),True)['brier'],.0625)
        self.assertAlmostEqual(metrics(y,np.array([1.,2.]),False)['mae'],1.)
        self.assertTrue(np.isfinite(logit(y)).all())

    def test_replay_uses_only_available_history(self):
        from hazardwatch.replay import forecast_date
        days = pd.date_range('2024-01-01',periods=120,name='day')
        counts = pd.DataFrame(np.random.default_rng(8).poisson(2,(120,2)),index=days,
                              columns=pd.Index(['A','B'],name='borough'))
        pop = {'A':500,'B':600}
        calendar = pd.Series(False,index=days)
        calendar.iloc[-1] = True
        f,x = dataset(counts,False,calendar,pop)
        model = build(('glm',{'strength':.1}),False).fit(x.iloc[:-4],f.actual.iloc[:-4])
        bundle = dict(model=model,adjustment=2,columns=list(x),binary=False,train_end=days[-3])
        new = forecast_date(bundle,counts.iloc[:-2],pop,days[-1],True)
        np.testing.assert_allclose(new.expected,model.predict(x.tail(2)))
        with self.assertRaisesRegex(ValueError,'history'):
            forecast_date(bundle,counts.iloc[:-3],pop,days[-1],True)
        with self.assertRaisesRegex(ValueError,'cutoff'):
            forecast_date(bundle,counts,pop,days[-2],False)

    def test_paired_block_comparison(self):
        from hazardwatch.phase4_report import compare
        pred = pd.DataFrame({'actual':[0,1]*30,'day':np.repeat(np.arange(30),2),
                             'selected':[0,1]*30,'reference':.5})
        result = compare(pred,True,'reference',repeats=10)
        for key in ('delta','low','high'):
            self.assertEqual(result[key],-.25)

    def test_snapshot_guards(self):
        from hazardwatch.phase4_data import prepare, EXPECTED
        frame = pd.MultiIndex.from_product([pd.date_range('2023-11-01','2026-10-30'),
                                            range(33)],names=['day','borough']).to_frame(index=False)
        frame['holiday'] = 0
        frame['population_2021'] = 100
        for target, n in EXPECTED.items():
            frame[target] = 0.
            frame.loc[0,target] = n
            frame.loc[frame.day.eq('2023-12-31'),target] = np.nan
        matrices,_,_ = prepare(frame)
        self.assertEqual(matrices['fires'].isna().sum().sum(),33)
        with self.assertRaisesRegex(ValueError, 'snapshot'):
            prepare(frame.iloc[1:])
        with self.assertRaisesRegex(ValueError, 'hazmat'):
            prepare(frame.fillna({'hazmat':0}))

    def test_weather_cutoff_uses_london_clock(self):
        from hazardwatch.forecast_weather import as_of_weather
        dates = ['2026-01-10','2026-07-10']
        times = ['2026-01-09T18:00:00Z','2026-07-09T17:00:00Z','2026-07-09T17:01:00Z']
        weather = pd.DataFrame(dict(day=dates+[dates[1]],borough='A',issued_utc=times,
                                    available_utc=times,forecast_rain_mm=[2,3,40],
                                    forecast_max_c=17,forecast_gust_ms=4))
        keys = pd.DataFrame(dict(day=pd.to_datetime(dates),borough='A'))
        self.assertEqual(as_of_weather(weather,keys).forecast_rain_mm.tolist(),[2,3])
        with self.assertRaisesRegex(ValueError,'coverage'):
            as_of_weather(weather.drop(index=1),keys)
        with self.assertRaisesRegex(ValueError,'UTC'):
            as_of_weather(weather.assign(available_utc='2026-01-01'),keys)

    def test_group_shapley_interaction(self):
        from hazardwatch.contributions import shapley
        rows = pd.DataFrame({'a':[2.], 'b':[3.]})
        result = shapley(lambda x:(x.a*x.b).to_numpy(),rows,rows*0,{'A':['a'],'B':['b']})
        np.testing.assert_allclose(result[['base','prediction','A','B']],[[0,6,3,3]])
