"""Exact group Shapley values for the frozen November research replay."""
import argparse
import json
from math import comb
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn

from .experiments import ROOT, TASKS, dataset, infer
from .phase4_data import local_data, prepare
from .replay import replay_inputs


def group_columns(columns):
    groups = {
        'location': [c for c in columns if c.startswith('area_')] + ['log_population'],
        'calendar': [c for c in columns if c.startswith(('weekday_', 'sin', 'cos'))] + ['holiday'],
        'recent_counts': ['lag2', 'last_week', 'lag14'],
        'rolling_history': ['mean7', 'mean14', 'mean_28', 'std28'],
        'long_run_history': ['expanding_mean'],
        'london_history': ['london_week'],
    }
    if 'forecast_rain_mm' in columns:
        from .forecast_weather import FIELDS
        groups['forecast_weather'] = FIELDS
    if sorted(sum(groups.values(), [])) != sorted(columns):
        raise ValueError('Unmapped or repeated feature')
    return groups


def shapley(predict, rows, reference, groups):
    """Average each group's marginal effect over every coalition size."""
    n = len(groups)
    selectors = np.array([rows.columns.isin(cols) for cols in groups.values()])
    if not np.all(selectors.sum(axis=0) == 1):
        raise ValueError('Groups must partition all inputs')
    values = []
    for mask in range(1 << n):
        take = selectors[[bool(mask & (1 << i)) for i in range(n)]].any(axis=0)
        mixed = np.where(take, rows.to_numpy()[:,None,:], reference.to_numpy()[None,:,:])
        features = pd.DataFrame(mixed.reshape(-1,len(take)), columns=rows.columns)
        values.append(predict(features).reshape(len(rows),len(reference)).mean(axis=1))
    result = pd.DataFrame({'base':values[0], 'prediction':values[-1]})
    for i, key in enumerate(groups):
        bit = 1 << i
        result[key] = sum((values[s|bit]-values[s]) / (n*comb(n-1,s.bit_count()))
                          for s in range(1<<n) if not s & bit)
    np.testing.assert_allclose(result.base + result[list(groups)].sum(axis=1),
                               result.prediction, atol=1e-7)
    return result


def explain(run, weather=None):
    meta = json.loads((run/'run.json').read_text())
    if meta['sklearn'] != sklearn.__version__:
        raise ValueError('Use the original scikit-learn version')
    matrices, calendar, pop = prepare(local_data())
    replay = pd.read_csv(run/'replay-2026-11-01-holiday-no.csv').set_index('borough')
    results = []
    for task, (target, binary) in TASKS.items():
        bundle = joblib.load(run/task/'model.joblib')
        counts = matrices[target]
        keys, rows = replay_inputs(bundle,counts,pop,'2026-11-01',False,weather)
        f,x = dataset(counts,binary,calendar,pop)
        if meta.get('weather'):
            saved = pd.read_csv(run/'weather.csv',parse_dates=['day'])
            pd.testing.assert_frame_equal(f[['day','borough']],saved[['day','borough']])
            x = x.join(saved.drop(columns=['day','borough']))
        background = x[f.day<=bundle['train_end']].sample(128,random_state=meta['seed'])
        groups = group_columns(rows.columns)
        parts = shapley(lambda a: infer(bundle['model'],a,binary),rows,background,groups)
        column = task + ('_probability' if binary else '_expected')
        np.testing.assert_allclose(parts.prediction,replay.loc[keys.borough,column],atol=1e-7)
        results.append(pd.concat([keys.assign(task=task),parts],axis=1))
    full = pd.concat(results,ignore_index=True)
    full.to_csv(run/'replay_contributions.csv',index=False)
    summary = full[list(groups)].abs().groupby(full.task).mean()
    summary.to_csv(run/'mean_absolute_contributions.csv')
    print(summary.round(5).to_string())


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--run',type=Path)
    parser.add_argument('--weather',type=Path)
    args = parser.parse_args()
    explain(args.run or max(p.parent for p in ROOT.glob('*/COMPLETE')), pd.read_csv(args.weather) if args.weather else None)
