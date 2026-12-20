"""Monitor the Phase 4 v1 feature distributions without using target labels."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import ks_2samp, wasserstein_distance

from .experiments import ROOT, TASKS, dataset
from .phase4_data import local_data, prepare

POLICY = 'seasonal-v2'
OUTPUT = ROOT.parents[1]/'phase5'/'drift'
KEYS = ['day','borough']
HISTORY = ['last_week','mean_28','expanding_mean','london_week','lag2','lag14',
           'mean7','mean14','std28']
YEAR = pd.offsets.Day(364)
WINDOW = 28


def period(data, end):
    dates = pd.date_range(end=end, periods=WINDOW)
    return data.loc[data.day.between(dates[0], dates[-1])].reset_index(drop=True)


def validate(frame, training, binary):
    if set(frame) != set(training) or not frame.columns.is_unique:
        raise ValueError('Expected day, borough and the original model features')
    frame = frame[training.columns].copy()
    frame['day'] = pd.to_datetime(frame.day,format='%Y-%m-%d')
    dates = pd.date_range(end=frame.day.max(),periods=WINDOW)
    areas = sorted(training.borough.unique())
    if (len(areas)!=33 or len(frame)!=WINDOW*33 or frame.duplicated(KEYS).any()
            or not frame.day.isin(dates).all() or not frame.borough.isin(areas).all()):
        raise ValueError('Expected 28 consecutive dates and all 33 boroughs exactly once per day')
    frame = frame.sort_values(KEYS).reset_index(drop=True)
    x = frame.drop(columns=KEYS).astype(float)
    if not np.isfinite(x).all().all():
        raise ValueError('Non-finite feature values')
    if (x[HISTORY]<0).any().any() or (x[['lag2','lag14','last_week']]%1!=0).any().any():
        raise ValueError('Invalid lag or rolling feature')
    if binary and (x[['last_week','mean_28','expanding_mean','london_week']]>1).any().any():
        raise ValueError('Event rates must be in [0,1]')
    fixed = [c for c in x if c.startswith('area_')] + ['log_population']
    lookup = training.drop_duplicates('borough').set_index('borough')
    if not np.allclose(x[fixed],lookup.loc[frame.borough,fixed],rtol=0,atol=1e-10):
        raise ValueError('Location encoding or population changed')
    if (not x.holiday.isin([0,1]).all() or
            not x.groupby(frame.day)[['holiday','london_week']].nunique().eq(1).all().all()):
        raise ValueError('Invalid calendar or London-wide inputs')
    angle = 2*np.pi*frame.day.dt.dayofyear/365.25
    expected = pd.get_dummies(frame.day.dt.weekday,prefix='weekday',dtype=float)
    for harmonic in (1,2):
        expected[f'sin{harmonic}'] = np.sin(harmonic*angle)
        expected[f'cos{harmonic}'] = np.cos(harmonic*angle)
    if not np.allclose(x[expected.columns],expected,rtol=0,atol=1e-10):
        raise ValueError('Date encodings do not match target dates')
    return pd.concat([frame[KEYS],x],axis=1)


def distances(reference,current):
    rows = []
    for feature in HISTORY:
        a,b = reference[feature],current[feature]
        if feature=='london_week':
            a = a.groupby(reference.day).first()
            b = b.groupby(current.day).first()
        rows.append(dict(feature=feature,reference_mean=a.mean(),current_mean=b.mean(),
                         ks=ks_2samp(a,b,method='asymp').statistic,
                         wasserstein=wasserstein_distance(a,b)))
    return pd.DataFrame(rows).set_index('feature')


def monitor(training,current,binary):
    current = validate(current,training,binary)
    end = current.day.max()
    reference = period(training,end-YEAR)
    if len(reference)!=len(current):
        raise ValueError('No complete 52-week reference in frozen history')
    history = []
    cursor = min(current.day.min()-pd.offsets.Day(),training.day.max())
    while cursor-YEAR >= training.day.min():
        early,late = period(training,cursor-YEAR),period(training,cursor)
        if len(early)==len(late)==len(current):
            history.append(distances(early,late).assign(end=cursor))
        cursor -= pd.offsets.Day(WINDOW)
    if len(history)<12:
        raise ValueError('Too few complete historical comparisons')
    calibration = pd.concat(history)
    scores = distances(reference,current)
    scores['limit'] = calibration.groupby(level=0).ks.quantile(.95).clip(lower=.1)
    scores['review'] = scores.ks >= scores.limit
    shifts = current.groupby('borough')[HISTORY].mean()-reference.groupby('borough')[HISTORY].mean()
    return scores,calibration,shifts


def record(client, exp_id, task, entry, training, current, binary, scope):
    scores,calibration,shifts = monitor(training,current,binary)
    end = current.day.max()
    params = dict(task=task,model_uri=entry['uri'],scope=scope,policy=POLICY,
                  first=str(current.day.min().date()),last=str(end.date()),
                  reference_end=str((end-YEAR).date()),windows=int(calibration.end.nunique()))
    digest = hashlib.sha256(json.dumps(params,sort_keys=True).encode())
    for frame in (training,current):
        digest.update(pd.util.hash_pandas_object(frame,index=False).values.tobytes())
    signature = digest.hexdigest()
    out = OUTPUT/task/signature
    out.mkdir(parents=True,exist_ok=True)
    scores.to_csv(out/'features.csv')
    shifts.to_csv(out/'borough_mean_changes.csv')
    calibration.to_csv(out/'calibration.csv')
    flagged = scores.index[scores.review].tolist()
    status = 'REVIEW' if flagged else 'CLEAR'
    (out/'summary.json').write_text(json.dumps(dict(params,status=status,flagged=flagged),indent=2)+'\n')
    existing = client.search_runs([exp_id],filter_string=(
        f"tags.input_id = '{signature}' and attributes.status = 'FINISHED'"))
    if existing:
        run_id = existing[0].info.run_id
    else:
        run_id = client.create_run(exp_id,run_name=f'{task} · {scope} · {status}',
                                   tags={'input_id':signature,'status':status,'scope':scope}).info.run_id
        try:
            for key,value in params.items():
                client.log_param(run_id,key,value)
            client.log_metric(run_id,'features_flagged',len(flagged))
            for key,row in scores.iterrows():
                client.log_metric(run_id,'ks_'+key,float(row.ks))
                client.log_metric(run_id,'limit_'+key,float(row.limit))
            client.log_artifacts(run_id,str(out))
        except Exception:
            client.set_terminated(run_id,status='FAILED')
            raise
        client.set_terminated(run_id)
    return dict(**params,status=status,features=', '.join(flagged),run_id=run_id)


def main():
    from mlflow import MlflowClient
    parser = argparse.ArgumentParser()
    parser.add_argument('--task',choices=TASKS)
    parser.add_argument('--input',type=Path)
    args = parser.parse_args()
    if bool(args.task)!=bool(args.input):
        parser.error('Provide --input and --task together')
    entries = {v['task']:v for v in json.loads((OUTPUT.parent/'registry.json').read_text())}
    uri = 'sqlite:///'+str(ROOT/'mlflow.db')
    client = MlflowClient(tracking_uri=uri,registry_uri=uri)
    name = 'hazardwatch-drift'
    exp = client.get_experiment_by_name(name)
    exp_id = exp.experiment_id if exp else client.create_experiment(
        name,artifact_location=(OUTPUT/'artifacts').as_uri())
    matrices,calendar,population = prepare(local_data())
    results = []
    for task in ([args.task] if args.task else TASKS):
        target,binary = TASKS[task]
        entry = entries[task]
        model = client.get_model_version(entry['name'],str(entry['version']))
        if model.tags['identity'] != entry['identity'] or model.tags['task']!=task:
            raise ValueError('Registry lineage mismatch')
        f,x = dataset(matrices[target],binary,calendar,population)
        training = pd.concat([f[KEYS],x],axis=1)
        if training.day.max()!=pd.Timestamp(entry['cutoff']):
            raise ValueError('Model cutoff mismatch')
        if args.input:
            current = pd.read_csv(args.input,parse_dates=['day'])
            if current.day.min()<=training.day.max():
                raise ValueError('Incoming window must follow training')
            scope = 'incoming'
        else:
            current = period(training,training.day.max())
            scope = 'historical'
        results.append(record(client,exp_id,task,entry,training,current,binary,scope))
    summary = pd.DataFrame(results)
    summary.to_csv(OUTPUT/(scope+('-'+args.task if args.task else '')+'.csv'),index=False)
    print(summary.to_string(index=False))


if __name__=='__main__':
    main()
