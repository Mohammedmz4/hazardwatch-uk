"""Walk-forward evaluation of next-day London hazard attendances."""
from contextlib import closing
from pathlib import Path
import sqlite3

import numpy as np
import pandas as pd

DATA = Path(__file__).resolve().parents[1] / 'data'
BASELINES = ['last_week', 'mean_28', 'expanding_mean']
MODELS = BASELINES + ['poisson']
FAMILIES = {'fires': 'Fire', 'flooding': 'Flooding', 'hazmat': 'Hazardous materials'}


def panel(records, target="fires"):
    # Input groups include non-fire attendances, establishing London coverage.
    counts = records.pivot(index='day', columns='borough', values=target).fillna(0)
    counts.index = pd.to_datetime(counts.index)
    return counts.sort_index().asfreq('D')


def load_counts(target='fires'):
    uri = (DATA / 'hazardwatch.sqlite').as_uri() + '?mode=ro'
    with closing(sqlite3.connect(uri, uri=True)) as db:
        records = pd.read_sql_query("""
            SELECT call_date AS day, IncGeo_BoroughName AS borough,
                   sum(CASE WHEN family=? THEN 1 ELSE 0 END) AS n
            FROM lfb_analysis GROUP BY 1,2""", db, params=(FAMILIES[target],))
    counts = panel(records, "n")
    if counts.shape[1] != 33:
        raise ValueError('Expected 33 boroughs')
    for key, totals in [('day', counts.sum(axis=1, min_count=1).dropna()),
                        ('borough', counts.sum())]:
        source = 'daily' if key == 'day' else 'boroughs'
        ref = pd.read_csv(DATA / 'phase3' / (source + '.csv'), index_col=key)
        if key == 'day':
            ref.index = pd.to_datetime(ref.index)
        pd.testing.assert_series_equal(totals.sort_index(), ref[target].sort_index(),
                                       check_names=False, check_dtype=False)
    return counts


def features(counts):
    # Issue on D-1 before close. D-2 is the latest complete day assumed available.
    history = counts.shift(2)
    recent = history.rolling(28).mean()
    frame = pd.DataFrame({
        'actual': counts.stack(future_stack=True),
        'last_week': counts.shift(7).stack(future_stack=True),
        'mean_28': recent.stack(future_stack=True),
        'expanding_mean': history.expanding().mean().stack(future_stack=True),
    }).reset_index()
    frame['london_week'] = frame.day.map(history.mean(axis=1).rolling(7).mean())
    return frame.dropna().reset_index(drop=True)


def design(frame):
    day = frame.day.dt
    angle = 2 * np.pi * (day.dayofyear - 1) / 365.25
    return np.column_stack([
        np.ones(len(frame)), pd.get_dummies(frame.borough, drop_first=True, dtype=float),
        pd.get_dummies(day.weekday, drop_first=True, dtype=float),
        np.sin(angle), np.cos(angle), np.sin(2 * angle), np.cos(2 * angle),
        frame.mean_28, frame.london_week,
    ])


def predict(eta, binary):
    if binary:
        return np.exp(-np.logaddexp(0, -eta))
    return np.exp(eta)


def fit_glm(x, y, binary):
    """Newton updates for logistic or Poisson log likelihood with fixed L2 penalty."""
    beta = np.zeros(x.shape[1])
    beta[0] = np.log(max(y.mean(), 1e-6))
    if binary:
        beta[0] -= np.log(max(1 - y.mean(), 1e-6))
    penalty = np.eye(len(beta))
    penalty[0, 0] = 0
    for _ in range(40):
        mu = predict(x @ beta, binary)
        weights = mu * (1 - mu) if binary else mu
        step = np.linalg.solve((x.T * weights) @ x + penalty,
                               x.T @ (y - mu) - penalty @ beta)
        beta += step
        if np.max(np.abs(step)) < 1e-8:
            return beta
    raise RuntimeError('GLM fit did not converge')


def backtest(counts, binary=False):
    model = 'logistic' if binary else 'poisson'
    if binary:
        counts = counts.gt(0).astype(float).where(counts.notna())
    frame = features(counts)
    x = design(frame)
    y = frame.actual.to_numpy()
    first = counts.index.min() + pd.DateOffset(years=1)
    test = first + pd.DateOffset(years=1)
    if counts.index.max() < test:
        raise ValueError('Need a third year for testing')
    frame[model] = np.nan
    eligible = frame.day >= first
    for _, group in frame[eligible].groupby(frame.day.dt.to_period('M')):
        cutoff = group.day.min() - pd.offsets.Day(2)
        train = frame.day <= cutoff
        beta = fit_glm(x[train], y[train], binary)
        frame.loc[group.index, model] = predict(x[group.index] @ beta, binary)
    result = frame[eligible].copy()
    result['split'] = np.where(result.day < test, 'validation', 'test')
    if not np.isfinite(result[BASELINES + [model]]).all().all():
        raise ValueError('Invalid forecast')
    return result


def scores(frame):
    rows = []
    binary = 'logistic' in frame
    for model in BASELINES + ['logistic' if binary else 'poisson']:
        error = frame[model] - frame.actual
        if binary:
            rows.append(dict(model=model, n=len(frame), brier=(error ** 2).mean(),
                             observed=frame.actual.mean(), predicted=frame[model].mean()))
            continue
        rows.append(dict(model=model, n=len(frame), mae=error.abs().mean(),
                         rmse=np.sqrt((error ** 2).mean()), bias=error.mean()))
    return pd.DataFrame(rows)


def save(results, out):
    print(out.name)
    out.mkdir(exist_ok=True)
    results.to_csv(out / 'predictions.csv', index=False)
    for keys, name in [(['split'], 'metrics'), (['split','borough'], 'boroughs'),
                       (['split',results.day.dt.to_period('M').rename('month')], 'months')]:
        table = results.groupby(keys).apply(scores, include_groups=False).droplevel(-1)
        table.to_csv(out / (name + '.csv'))
        if name == 'metrics':
            print(table.round(5).to_string())


def main():
    out = DATA / 'phase4'
    for target in FAMILIES:
        counts = load_counts(target)
        if target != 'hazmat':
            save(backtest(counts), out if target == 'fires' else out / 'flooding_counts')
        if target != 'fires':
            save(backtest(counts, binary=True), out / (target + '_probability'))


if __name__ == '__main__':
    main()
