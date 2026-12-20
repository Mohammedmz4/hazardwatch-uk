"""Compare paired borough forecasts. This module never modifies model aliases."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .experiments import ROOT, TASKS
from .phase4_report import compare

CORE = '20261220T152207Z'
EXTENDED = '20261220T155157Z'
KEYS = ['day', 'borough']
POLICY = 'paired-v1'
OUT = ROOT.parents[1]/'phase5'/'comparisons'


def paired(left, right, binary, prospective=False):
    """Require identical target populations, labels and forecasting windows."""
    column = 'prediction' if prospective else ('calibrated' if binary else 'selected')
    frames = []
    for frame in (left, right):
        data = frame.copy()
        data['day'] = pd.to_datetime(data.day, format='%Y-%m-%d')
        if (data.empty or data[KEYS].isna().any().any() or data.duplicated(KEYS).any()
                or not np.isfinite(data[['actual',column]]).all().all()
                or (data[['actual',column]] < 0).any().any()
                or (data.actual % 1 != 0).any()
                or (binary and (data[['actual',column]] > 1).any().any())):
            raise ValueError('Missing, duplicate or invalid observations')
        frames.append(data.set_index(KEYS).sort_index())
    a,b = frames
    if not a.index.equals(b.index) or not np.array_equal(a.actual,b.actual):
        raise ValueError('Unmatched dates, boroughs or outcomes')
    if not prospective and not a.origin.equals(b.origin):
        raise ValueError('Outer evaluation windows differ')
    result = pd.DataFrame(dict(actual=a.actual, reference=a[column], selected=b[column])).reset_index()
    dates = pd.date_range(result.day.min(),result.day.max())
    if (result.borough.nunique()!=33 or len(result)!=33*len(dates)):
        raise ValueError('Expected consecutive days covering all 33 boroughs')
    return result


def validate_vintage(frame, model, task):
    """Check archived prediction provenance against a pinned registry version."""
    if model.tags.get('task') != task or model.tags.get('horizon')!='next_day':
        raise ValueError('Registry target mismatch')
    if not frame.model_uri.eq(f'models:/{model.name}/{model.version}').all():
        raise ValueError('Forecast version mismatch')
    day = pd.to_datetime(frame.day,format='%Y-%m-%d')
    if not frame.recorded_utc.str.endswith(('Z','+00:00'),na=False).all():
        raise ValueError('Expected UTC recording times')
    recorded = pd.to_datetime(frame.recorded_utc,format='ISO8601',utc=True)
    deadline = (day-pd.offsets.Hour(6)).dt.tz_localize('Europe/London')
    cutoff = pd.Timestamp(model.tags['cutoff'])
    created = pd.Timestamp(model.creation_timestamp,unit='ms',tz='UTC')
    if (recorded.isna().any() or (recorded > deadline).any() or (recorded < created).any()
            or (day < cutoff+pd.offsets.Day(2)).any()):
        raise ValueError('Forecast outside the eligible window')


def evaluate(data, binary, prospective=False):
    """Compute absolute error or Brier loss and paired diagnostics."""
    y = data.actual
    error = data[['reference','selected']].sub(y,axis=0)
    losses = error.pow(2) if binary else error.abs()
    periods = losses.groupby(data.day.dt.to_period('M')).mean()
    areas = losses.groupby(data.borough).mean()
    stats = compare(data,binary,'reference')
    stats.pop('reference')
    stats.update(rows=len(data),days=data.day.nunique(),
                 reference_loss=losses.reference.mean(), challenger_loss=losses.selected.mean(),
                 reference_bias=error.reference.mean(), challenger_bias=error.selected.mean(),
                 months_won=int((periods.selected<periods.reference).sum()),months=len(periods),
                 boroughs_won=int((areas.selected<areas.reference).sum()))
    calibration = []
    if binary:
        for key in ('reference','selected'):
            bins = pd.cut(data[key],np.linspace(0,1,11),include_lowest=True)
            grouped = data.groupby(bins,observed=True).agg(
                n=('actual','size'),observed=('actual','mean'),predicted=(key,'mean'))
            stats[key+'_ece'] = (grouped.n*(grouped.predicted-grouped.observed).abs()).sum()/len(data)
            calibration.append(grouped.rename_axis('bin').reset_index().assign(model=key))
    reasons = []
    if not prospective:
        reasons.append('Historical evaluation only')
    if stats['days'] < 90:
        reasons.append('Fewer than 90 consecutive days')
    if stats['high'] >= 0:
        reasons.append('No clear paired loss reduction')
    if stats['months_won']*2 <= stats['months'] or stats['boroughs_won'] <= 16:
        reasons.append('Improvement lacks a majority across months or boroughs')
    if binary and stats['selected_ece'] > stats['reference_ece']:
        reasons.append('Calibration error increased')
    details = {'months.csv':periods.reset_index(),'boroughs.csv':areas.reset_index()}
    if calibration:
        details['calibration.csv'] = pd.concat(calibration,ignore_index=True)
    return stats,details,reasons


def record(client, experiment_id, task, left, right, info, prospective):
    binary = TASKS[task][1]
    data = paired(left,right,binary,prospective)
    stats,details,reasons = evaluate(data,binary,prospective)
    decision = 'HOLD' if reasons else 'REVIEW'
    params = dict(info,task=task,policy=POLICY,metric='Brier' if binary else 'MAE',
                  first=str(data.day.min().date()),last=str(data.day.max().date()))
    identity = hashlib.sha256(json.dumps(params,sort_keys=True).encode()).hexdigest()
    directory = OUT/task/identity
    directory.mkdir(parents=True,exist_ok=True)
    for filename,frame in details.items():
        frame.to_csv(directory/filename,index=False)
    report = dict(params=params,metrics=stats,decision=decision,reasons=reasons)
    (directory/'decision.json').write_text(json.dumps(report,indent=2,allow_nan=False)+'\n')
    matches = client.search_runs([experiment_id],filter_string=(
        f"tags.comparison_id = '{identity}' and attributes.status = 'FINISHED'"))
    if matches:
        run_id = matches[0].info.run_id
    else:
        run = client.create_run(experiment_id,run_name=f'{task} · {decision}',tags={
            'comparison_id':identity,'decision':decision,'reason':' | '.join(reasons) or 'Manual review required'})
        run_id = run.info.run_id
        try:
            for key,value in params.items():
                client.log_param(run_id,key,value)
            for key,value in stats.items():
                client.log_metric(run_id,key,float(value))
            client.log_artifacts(run_id,str(directory))
        except Exception:
            client.set_terminated(run_id,status='FAILED')
            raise
        client.set_terminated(run_id)
    return dict(task=task,decision=decision,run_id=run_id,**stats)


def main():
    from mlflow import MlflowClient
    parser = argparse.ArgumentParser()
    parser.add_argument('--task',choices=TASKS)
    parser.add_argument('--versions',nargs=2,type=int,metavar=('REFERENCE','CHALLENGER'))
    parser.add_argument('--files',nargs=2,type=Path,metavar=('REFERENCE','CHALLENGER'))
    args = parser.parse_args()
    prospective = args.task is not None
    if any([args.task,args.versions,args.files]) and not all([args.task,args.versions,args.files]):
        parser.error('Supply --task, --versions and --files together')
    if prospective and args.versions[0]==args.versions[1]:
        parser.error('Choose distinct versions')
    db = ROOT/'mlflow.db'
    if not db.is_file():
        raise FileNotFoundError(db)
    uri = 'sqlite:///'+str(db)
    client = MlflowClient(tracking_uri=uri,registry_uri=uri)
    experiment_name = 'hazardwatch-comparisons'
    exp = client.get_experiment_by_name(experiment_name)
    exp_id = exp.experiment_id if exp else client.create_experiment(
        experiment_name,artifact_location=(OUT/'artifacts').as_uri())
    results = []
    for task in ([args.task] if prospective else TASKS):
        if prospective:
            paths = args.files
            name = 'hazardwatch-london-'+task.replace('_','-')
            models = [client.get_model_version(name,str(v)) for v in args.versions]
            labels = [f'models:/{name}/{v}' for v in args.versions]
        else:
            paths = [ROOT/run/task/'predictions.csv' for run in (CORE,EXTENDED)]
            labels = [CORE,EXTENDED]
        frames = [pd.read_csv(path) for path in paths]
        if prospective:
            boroughs = set(pd.read_csv(ROOT/EXTENDED/task/'predictions.csv',usecols=['borough']).borough)
            for frame,model in zip(frames,models):
                if set(frame.borough) != boroughs:
                    raise ValueError('Unexpected borough names')
                validate_vintage(frame,model,task)
        info = dict(scope='prospective' if prospective else 'historical',
                    reference=labels[0],challenger=labels[1])
        for key,path in zip(('reference_sha256','challenger_sha256'),paths):
            info[key] = hashlib.sha256(path.read_bytes()).hexdigest()
        results.append(record(client,exp_id,task,*frames,info,prospective))
    output = pd.DataFrame(results)
    if not prospective:
        output.to_csv(OUT/'historical.csv',index=False)
    print(output.to_string(index=False))


if __name__=='__main__':
    main()
