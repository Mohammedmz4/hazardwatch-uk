"""Monitor next-day London forecasts, with separate historical and prospective paths."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .challenge import EXTENDED, KEYS, validate_vintage
from .experiments import ROOT, TASKS

OUT = ROOT.parents[1]/'phase5'/'performance'
POLICY = 'performance-v1'
WINDOW = 28


def align(forecasts, outcomes, areas, binary):
    """Only score a date once all 33 outcomes are known."""
    fields = ['prediction'] if binary else ['prediction','lower','upper']
    f = forecasts[KEYS+fields].copy()
    y = outcomes[KEYS+['actual']].copy()
    for frame in (f,y):
        frame['day'] = pd.to_datetime(frame.day,format='%Y-%m-%d')
        if (frame[KEYS].isna().any().any() or frame.duplicated(KEYS).any()
                or not frame.borough.isin(areas).all()):
            raise ValueError('Invalid or duplicate date and borough')
    if f.empty or len(areas)!=33 or len(f)!=33*len(pd.date_range(f.day.min(),f.day.max())):
        raise ValueError('Expected complete daily forecasts for 33 boroughs')
    if not np.isfinite(f[fields]).all().all() or (f[fields]<0).any().any():
        raise ValueError('Invalid forecast')
    if binary and (f.prediction>1).any():
        raise ValueError('Invalid probability')
    if not binary and (f.lower>f.upper).any():
        raise ValueError('Reversed prediction interval')
    known = y.actual.dropna()
    if (not np.isfinite(known).all() or (known<0).any() or (known%1!=0).any()
            or (binary and (known>1).any())):
        raise ValueError('Invalid observed target')
    joined = f.merge(y,how='left',on=KEYS,validate='one_to_one').sort_values(KEYS)
    coverage = joined.groupby('day').actual.count().rename('reported').to_frame()
    coverage['pending'] = 33-coverage.reported
    complete = coverage.index[coverage.pending==0]
    return joined[joined.day.isin(complete)].copy(),coverage


def score(frame, binary):
    err = frame.prediction - frame.actual
    stats = dict(rows=len(frame),observed=frame.actual.mean(),forecast=frame.prediction.mean(),
                 bias=err.mean())
    if binary:
        bins = pd.cut(frame.prediction,np.linspace(0,1,11),include_lowest=True)
        ece = err.groupby(bins,observed=True).sum().abs().sum()/len(frame)
        return dict(stats,brier=(err**2).mean(),ece=ece)
    return dict(stats,mae=err.abs().mean(),rmse=np.sqrt((err**2).mean()),
                coverage=frame.actual.between(frame.lower,frame.upper).mean(),
                mean_width=(frame.upper-frame.lower).mean())


def assess(frame, coverage, binary):
    metric = 'brier' if binary else 'mae'
    details = {'completeness':coverage.reset_index()}
    results = dict(complete_days=int((coverage.pending==0).sum()),
                   pending_days=int((coverage.pending>0).sum()))
    if frame.empty:
        return 'PENDING',results,details
    results.update(score(frame,binary))
    for label,key in [('daily','day'),('boroughs','borough')]:
        details[label] = pd.DataFrame([{key:k,**score(g,binary)} for k,g in frame.groupby(key)])
    if binary:
        bins = pd.cut(frame.prediction,np.linspace(0,1,11),include_lowest=True)
        details['reliability'] = frame.groupby(bins,observed=True).agg(
            rows=('actual','size'),observed=('actual','mean'),forecast=('prediction','mean')
        ).rename_axis('bin').reset_index()
    daily = details['daily'].set_index('day').reindex(coverage.index)
    daily['rolling_loss'] = daily[metric].rolling(WINDOW).mean()
    daily['prior_loss'] = daily[metric].shift(WINDOW).rolling(3*WINDOW).mean()
    details['daily'] = daily.reset_index()
    rows = []
    # Anchor complete 28-day blocks at the latest fully reported date.
    end = frame.day.max()
    while end >= coverage.index.min()+pd.offsets.Day(WINDOW-1):
        start = end-pd.offsets.Day(WINDOW-1)
        subset = frame[frame.day.between(start,end)]
        if len(subset)==WINDOW*33:
            current = score(subset,binary)
            prior = daily.loc[end,'prior_loss']
            reasons = []
            if pd.notna(prior) and current[metric]>1.10*prior:
                reasons.append('loss increase')
            if binary and current['ece']>0.05:
                reasons.append('calibration')
            if not binary and current['coverage']<0.85:
                reasons.append('interval coverage')
            status = 'REVIEW' if reasons else ('WARMUP' if pd.isna(prior) else 'CLEAR')
            rows.append(dict(start=start,end=end,**current,prior_loss=prior,
                             status=status,reasons=', '.join(reasons)))
        end -= pd.offsets.Day(WINDOW)
    details['windows'] = pd.DataFrame(rows)
    results['review_windows'] = sum(r['status']=='REVIEW' for r in rows)
    if not rows or rows[0]['end']!=frame.day.max():
        return 'PENDING',results,details
    latest = rows[0]
    results['latest_'+metric] = latest[metric]
    if pd.notna(latest['prior_loss']):
        results['prior_loss'] = latest['prior_loss']
    return latest['status'],results,details


def log(client, experiment, inputs, status, metrics, tables):
    signature = hashlib.sha256(json.dumps(inputs,sort_keys=True).encode()).hexdigest()
    directory = OUT/inputs['task']/signature
    directory.mkdir(parents=True,exist_ok=True)
    for name,table in tables.items():
        table.to_csv(directory/(name+'.csv'),index=False)
    summary = dict(**inputs,status=status,**metrics)
    (directory/'summary.json').write_text(json.dumps(summary,indent=2,allow_nan=False)+'\n')
    existing = client.search_runs([experiment],filter_string=(
        f"tags.monitor_id = '{signature}' and attributes.status = 'FINISHED'"))
    if existing:
        run_id = existing[0].info.run_id
    else:
        run = client.create_run(experiment,run_name=f"{inputs['task']} · {inputs['scope']} · {status}",
                                 tags=dict(monitor_id=signature,review=status,scope=inputs['scope']))
        run_id = run.info.run_id
        try:
            for key,value in inputs.items():
                client.log_param(run_id,key,value)
            for key,value in metrics.items():
                client.log_metric(run_id,key,float(value))
            client.log_artifacts(run_id,str(directory))
        except Exception:
            client.set_terminated(run_id,status='FAILED')
            raise
        client.set_terminated(run_id)
    return dict(summary,run_id=run_id)


def main():
    from mlflow import MlflowClient
    parser = argparse.ArgumentParser()
    parser.add_argument('--task',choices=TASKS)
    parser.add_argument('--version',type=int)
    parser.add_argument('--forecasts',type=Path)
    parser.add_argument('--outcomes',type=Path)
    args = parser.parse_args()
    supplied = [args.task,args.version,args.forecasts,args.outcomes]
    if any(v is not None for v in supplied) and not all(supplied):
        parser.error('Supply task, version, forecasts and outcomes together')
    uri = 'sqlite:///'+str(ROOT/'mlflow.db')
    client = MlflowClient(tracking_uri=uri,registry_uri=uri)
    name = 'hazardwatch-performance'
    experiment = client.get_experiment_by_name(name)
    exp_id = experiment.experiment_id if experiment else client.create_experiment(
        name,artifact_location=(OUT/'artifacts').as_uri())
    scope = 'prospective' if args.task else 'historical'
    records = []
    for task in ([args.task] if args.task else TASKS):
        binary = TASKS[task][1]
        archive = pd.read_csv(ROOT/EXTENDED/task/'predictions.csv')
        areas = set(archive.borough)
        if args.task:
            model = client.get_model_version('hazardwatch-london-'+task.replace('_','-'),str(args.version))
            source = f'models:/{model.name}/{model.version}'
            forecasts = pd.read_csv(args.forecasts)
            outcomes = pd.read_csv(args.outcomes)
            validate_vintage(forecasts,model,task)
            now = pd.Timestamp.now(tz='Europe/London').normalize().tz_localize(None)
            if (pd.to_datetime(outcomes.day)[outcomes.actual.notna()]>=now).any():
                raise ValueError('Outcomes must cover completed London days')
        else:
            source = EXTENDED
            forecasts = archive.rename(columns={('calibrated' if binary else 'selected'):'prediction'})
            outcomes = archive[KEYS+['actual']]
        frame,coverage = align(forecasts,outcomes,areas,binary)
        status,metrics,tables = assess(frame,coverage,binary)
        dig = hashlib.sha256()
        for data in (forecasts,outcomes):
            dig.update(pd.util.hash_pandas_object(data,index=False).values.tobytes())
        params = dict(task=task,scope=scope,source=source,policy=POLICY,
                      inputs_sha256=dig.hexdigest(),first=str(coverage.index.min().date()),
                      last=str(coverage.index.max().date()),
                      scored_through='none' if frame.empty else str(frame.day.max().date()))
        records.append(log(client,exp_id,params,status,metrics,tables))
    summary = pd.DataFrame(records)
    summary.to_csv(OUT/(scope+('-'+args.task if args.task else '')+'.csv'),index=False)
    print(summary.drop(columns=['inputs_sha256']).to_string(index=False))


if __name__=='__main__':
    main()
