"""Nested, date-blocked model selection for the four London workload tasks."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import platform
import shutil

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.ensemble import (RandomForestClassifier, RandomForestRegressor,
                              HistGradientBoostingClassifier, HistGradientBoostingRegressor)
from sklearn.linear_model import LogisticRegression, PoissonRegressor
from sklearn.metrics import (average_precision_score, log_loss, mean_poisson_deviance,
                             roc_auc_score)
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .forecast import DATA, BASELINES, features
from .phase4_data import local_data, prepare

TASKS = {'fire_count': ('fires', False), 'flood_count': ('flooding', False),
         'flood_event': ('flooding', True), 'hazmat_event': ('hazmat', True)}
SEED = 42
DAY = pd.offsets.Day()
ROOT = DATA / 'phase4' / 'experiments'


def dataset(counts, binary, calendar, population):
    target = counts.gt(0).astype(float).where(counts.notna()) if binary else counts
    f = features(target)
    day = f.day.dt
    angle = 2 * np.pi * day.dayofyear / 365.25
    x = pd.get_dummies(f.borough, prefix='area', dtype=float)
    x = x.join(pd.get_dummies(day.weekday, prefix='weekday', dtype=float))
    for k in (1, 2):
        x[f'sin{k}'] = np.sin(k * angle)
        x[f'cos{k}'] = np.cos(k * angle)
    x['holiday'] = f.day.map(calendar).astype(float)
    x['log_population'] = np.log(f.borough.map(population))
    x[BASELINES + ['london_week']] = f[BASELINES + ['london_week']]
    past = counts.shift(2)
    keys = pd.MultiIndex.from_frame(f[['day', 'borough']])
    for name, matrix in [('lag2', past), ('lag14', counts.shift(14)),
                         ('mean7', past.rolling(7).mean()), ('mean14', past.rolling(14).mean()),
                         ('std28', past.rolling(28).std())]:
        x[name] = matrix.stack(future_stack=True).reindex(keys).to_numpy()
    if not np.isfinite(x).all().all():
        raise ValueError('Missing history or context')
    return f, x


def candidates(binary):
    configs = [('glm', dict(strength=s)) for s in (0.001, 0.1, 1.0)]
    configs += [('forest', dict(min_samples_leaf=n)) for n in (25, 150)]
    configs += [('hist', dict(max_leaf_nodes=n, max_iter=m))
                for n, m in [(5, 50), (12, 80), (5, 120)]]
    if binary:
        configs.append(('glm', dict(strength=0.1, weighted=True)))
    return configs


def build(config, binary):
    name, params = config
    if name == 'glm':
        alpha = params['strength']
        if binary:
            model = LogisticRegression(C=1 / alpha, max_iter=500,
                                       class_weight='balanced' if params.get('weighted') else None)
        else:
            model = PoissonRegressor(alpha=alpha, max_iter=500)
        return make_pipeline(StandardScaler(), model)
    if name == 'forest':
        cls = RandomForestClassifier if binary else RandomForestRegressor
        return cls(n_estimators=32, max_features=0.65, random_state=SEED, n_jobs=1, **params)
    if name == 'hist':
        cls = HistGradientBoostingClassifier if binary else HistGradientBoostingRegressor
        return cls(loss='log_loss' if binary else 'poisson', learning_rate=0.06,
                   early_stopping=False, random_state=SEED, **params)
    from .extended_ml import booster
    return booster(name, params, binary)


def infer(model, x, binary):
    return model.predict_proba(x)[:, 1] if binary else model.predict(x)


def loss(y, p, binary):
    return float(np.mean((p-y)**2 if binary else np.abs(p-y)))


def metrics(y, p, binary):
    y, p = np.asarray(y), np.asarray(p)
    result = dict(n=len(y), actual=y.mean(), predicted=p.mean(), bias=(p-y).mean())
    if binary:
        return dict(result, brier=loss(y,p,True), log_loss=log_loss(y,p,labels=[0,1]),
                    average_precision=average_precision_score(y,p),
                    roc_auc=roc_auc_score(y,p) if np.unique(y).size == 2 else np.nan)
    return dict(result, mae=loss(y,p,False), rmse=np.sqrt(np.mean((p-y)**2)),
                deviance=mean_poisson_deviance(y,np.maximum(p,1e-8)))


def inner_splits(days, origin):
    # Three consecutive 60-day scoring windows. Last label is D-2.
    end = origin - DAY
    for i in (3, 2, 1):
        start = end - 60*i*DAY
        train = np.flatnonzero(days <= start - 2*DAY)
        valid = np.flatnonzero((days >= start) & (days < start + 60*DAY))
        if not len(train) or not len(valid):
            raise ValueError('Insufficient dated training or validation data')
        yield train, valid


def logit(p):
    p = np.clip(p, 1e-6, 1-1e-6)
    return np.log(p/(1-p)).reshape(-1,1)


def tune(f, x, origin, binary, trials, extended):
    y = f.actual.to_numpy()
    splits = list(inner_splits(f.day, origin))
    truth = np.concatenate([y[v] for _,v in splits])
    runs = []

    def evaluate(config):
        predictions = []
        for i, (train, valid) in enumerate(splits):
            model = build(config,binary).fit(x.iloc[train], y[train])
            p = infer(model,x.iloc[valid],binary)
            if not np.isfinite(p).all():
                raise ValueError('Non-finite predictions')
            predictions.append(p)
            trials.append(dict(origin=str(origin.date()), config=json.dumps(config),
                               fold=i, train_end=f.day.iloc[train[-1]], start=f.day.iloc[valid[0]],
                               end=f.day.iloc[valid[-1]], score=loss(y[valid],p,binary)))
        pred = np.concatenate(predictions)
        score = loss(truth,pred,binary)
        runs.append((score,config,pred))
        return score

    for config in candidates(binary):
        evaluate(config)
    if extended:
        from .extended_ml import search
        search(evaluate)
    score, config, pred = min(runs,key=lambda r:r[0])
    if binary:
        adjustment = LogisticRegression(C=10).fit(logit(pred),truth)
    else:
        adjustment = float(np.quantile(abs(truth-pred),0.9,method='higher'))
    return config, score, adjustment, runs


def permutation(model, x, y, binary):
    base = loss(y, infer(model,x,binary),binary)
    rng = np.random.default_rng(SEED)
    groups = {'borough':[c for c in x if c.startswith('area_')] + ['log_population'],
              'weekday':[c for c in x if c.startswith('weekday_')],
              'season':['sin1','sin2','cos1','cos2']}
    for c in x:
        if not any(c in cols for cols in groups.values()):
            groups[c] = [c]
    for name, cols in groups.items():
        deltas = []
        for _ in range(3):
            altered = x.copy()
            altered[cols] = x[cols].to_numpy()[rng.permutation(len(x))]
            deltas.append(loss(y,infer(model,altered,binary),binary)-base)
        yield dict(feature=name, increase=np.mean(deltas))


def experiment(f,x,binary,out,extended=False):
    out.mkdir()
    y = f.actual.to_numpy()
    # Fixed historical evaluation boundaries. Later observations stay reserved.
    stop = pd.Timestamp('2026-10-31')
    origins = pd.date_range('2025-11-01', periods=4, freq='3MS')
    trials, selections, predictions, importance = [], [], [], []
    for origin in [*origins, stop + DAY]:
        config, score, adjustment, runs = tune(f,x,origin,binary,trials,extended)
        train = np.flatnonzero(f.day <= origin-2*DAY)
        model = build(config,binary).fit(x.iloc[train],y[train])
        selections.append(dict(origin=str(origin.date()), config=json.dumps(config),
                               inner_score=score, train_end=f.day.iloc[train[-1]]))
        print(out.name,origin.date(),config,flush=True)
        if origin > stop:
            bundle = dict(model=model, adjustment=adjustment, binary=binary, config=config,
                          columns=list(x), train_end=str(f.day.iloc[train[-1]].date()))
            path = out / 'model.joblib'
            joblib.dump(bundle,path,compress=3)
            sample = x.iloc[train[-33:]]
            np.testing.assert_allclose(infer(joblib.load(path)['model'],sample,binary),
                                       infer(model,sample,binary))
            break
        valid = np.flatnonzero((f.day>=origin) & (f.day<min(origin+pd.DateOffset(months=3),stop)))
        xv = x.iloc[valid]
        rows = f.iloc[valid][['day','borough','actual',*BASELINES]].copy()
        rows['origin'] = origin
        rows['selected'] = infer(model,xv,binary)
        for family in sorted(set(r[1][0] for r in runs)):
            best = min((r for r in runs if r[1][0]==family),key=lambda r:r[0])[1]
            fitted = model if best==config else build(best,binary).fit(x.iloc[train],y[train])
            rows[family] = infer(fitted,xv,binary)
        p = rows.selected.to_numpy()
        if binary:
            rows['calibrated'] = adjustment.predict_proba(logit(p))[:,1]
        else:
            rows['lower'] = np.maximum(0,np.ceil(p-adjustment))
            rows['upper'] = np.floor(p+adjustment)
        predictions.append(rows)
        importance.extend(dict(origin=origin,**r) for r in permutation(model,xv,y[valid],binary))
        if extended:
            from .extended_ml import explain
            explain(model,xv,out,origin,x.iloc[train].sample(32, random_state=SEED))
    result = pd.concat(predictions,ignore_index=True)
    result['residual'] = result.actual-result.selected
    result.to_csv(out/'predictions.csv',index=False)
    pd.DataFrame(trials).to_csv(out/'trials.csv',index=False)
    pd.DataFrame(selections).to_csv(out/'selection.csv',index=False)
    pd.DataFrame(importance).to_csv(out/'importance.csv',index=False)
    names = [*BASELINES, 'selected', *sorted(set(r[1][0] for r in runs))]
    if binary:
        names.append('calibrated')
        reliability = []
        for name in ['selected','calibrated']:
            for band,g in result.groupby(pd.cut(result[name],np.linspace(0,1,11),
                                                  include_lowest=True),observed=True):
                reliability.append(dict(model=name,band=str(band),n=len(g),
                                        observed=g.actual.mean(),predicted=g[name].mean()))
        pd.DataFrame(reliability).to_csv(out/'calibration.csv',index=False)
    else:
        result['covered'] = result.actual.between(result.lower,result.upper)
    summary = []
    for key,groups in [('all',[('all',result)]),('origin',result.groupby('origin')),
                       ('borough',result.groupby('borough')),
                       ('month',result.groupby(result.day.dt.to_period('M')))]:
        for label,g in groups:
            for name in (names if key in ('all','origin') else ['selected']):
                stats = metrics(g.actual,g[name],binary)
                if not binary and name=='selected':
                    stats.update(coverage=g.covered.mean(),width=(g.upper-g.lower).mean())
                summary.append(dict(group=key,label=label,model=name,**stats))
    pd.DataFrame(summary).to_csv(out/'metrics.csv',index=False)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--extended',action='store_true')
    parser.add_argument('--input',type=Path,help='Frozen borough-day CSV from phase4_data')
    parser.add_argument('--weather',type=Path,help='Archived forecast vintages with actual availability')
    args = parser.parse_args()
    if args.extended:
        from .extended_ml import track
    frame = pd.read_csv(args.input,parse_dates=['day']) if args.input else local_data()
    matrices,calendar,population = prepare(frame)
    weather = None
    if args.weather:
        from .forecast_weather import as_of_weather
        example = features(matrices['fires'])
        weather = as_of_weather(pd.read_csv(args.weather),example)
    out = ROOT / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    out.mkdir(parents=True)
    meta = dict(seed=SEED, python=platform.python_version(), sklearn=sklearn.__version__,
                numpy=np.__version__, pandas=pd.__version__, extended=args.extended,
                snapshot='2026-10-30', training_delay_days=2, weather=weather is not None)
    if weather is not None:
        pd.concat([example[['day','borough']],weather],axis=1).to_csv(out/'weather.csv',index=False)
        shutil.copy(Path(__file__).with_name('forecast_weather.py'),out/'forecast_weather.py')
    (out/'run.json').write_text(json.dumps(meta,indent=2))
    shutil.copy(__file__,out/'experiments.py')
    shutil.copy(Path(__file__).with_name('phase4_data.py'),out/'phase4_data.py')
    shutil.copy(Path(__file__).with_name('forecast.py'),out/'forecast.py')
    for task,(target,binary) in TASKS.items():
        counts = matrices[target]
        f,x = dataset(counts,binary,calendar,population)
        if weather is not None:
            pd.testing.assert_frame_equal(f[['day','borough']],example[['day','borough']])
            x = x.join(weather)
        experiment(f,x,binary,out/task,args.extended)
    if args.extended:
        track(out,meta)
    (out/'COMPLETE').touch()
    print(out)


if __name__ == '__main__':
    main()
