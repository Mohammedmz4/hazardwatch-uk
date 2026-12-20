"""Train new research challengers on refreshed, complete London borough days."""
import argparse
import hashlib
import json
import os
import fcntl
from pathlib import Path
import tempfile

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.linear_model import LogisticRegression

from .experiments import TASKS, ROOT, build, dataset, infer, logit, loss
from .phase4_data import CURRENT_SQL, local_data

BASE = pd.Timestamp('2026-10-30')
DAY = pd.offsets.Day()
WINDOW = 28
BOROUGHS = {
    'BARKING AND DAGENHAM',
    'BARNET',
    'BEXLEY',
    'BRENT',
    'BROMLEY',
    'CAMDEN',
    'CITY OF LONDON',
    'CROYDON',
    'EALING',
    'ENFIELD',
    'GREENWICH',
    'HACKNEY',
    'HAMMERSMITH AND FULHAM',
    'HARINGEY',
    'HARROW',
    'HAVERING',
    'HILLINGDON',
    'HOUNSLOW',
    'ISLINGTON',
    'KENSINGTON AND CHELSEA',
    'KINGSTON UPON THAMES',
    'LAMBETH',
    'LEWISHAM',
    'MERTON',
    'NEWHAM',
    'REDBRIDGE',
    'RICHMOND UPON THAMES',
    'SOUTHWARK',
    'SUTTON',
    'TOWER HAMLETS',
    'WALTHAM FOREST',
    'WANDSWORTH',
    'WESTMINSTER',
}
# Repeat the model families and settings selected by the November v1 search.
CONFIGS = {
    'fire_count': ('glm', {'strength': 0.1}),
    'flood_count': ('glm', {'strength': 0.001}),
    'flood_event': ('glm', {'strength': 0.1, 'weighted': True}),
    'hazmat_event': ('forest', {'min_samples_leaf': 150}),
}
TARGETS = ['fires','flooding','hazmat']
COLUMNS = ['day','borough','population_2021','holiday',*TARGETS]
OUT = ROOT.parents[1]/'phase5'/'retraining'


def export(path):
    """Export current aggregates only. Allow the source's 36-month window to roll."""
    import psycopg
    from .eda import read
    with psycopg.connect(os.environ['NEON_DATABASE_URL'],sslmode='verify-full',
                          sslrootcert='/etc/ssl/certs/ca-certificates.crt',connect_timeout=30) as db:
        db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        db.execute("SET LOCAL statement_timeout = '120s'")
        mismatch = db.execute("""
            WITH source AS (
              SELECT call_date AS day, borough, count(*) AS n
              FROM hw_cloud.incidents GROUP BY 1,2
            )
            SELECT count(*) FROM source s FULL JOIN hw_cloud.borough_days d USING(day,borough)
            WHERE d.day IS NULL OR coalesce(s.n,0) <> coalesce(d.n,0)
        """).fetchone()[0]
        if mismatch:
            raise ValueError('Incident and enrichment snapshots disagree')
        frame = read(db,CURRENT_SQL)
    frame.to_csv(path,index=False)


def validate(frame):
    data = frame[COLUMNS].copy()
    data['day'] = pd.to_datetime(data.day,format='%Y-%m-%d')
    data = data.sort_values(['day','borough']).reset_index(drop=True)
    if (data.empty or data[['day','borough','population_2021','holiday']].isna().any().any()
            or data.duplicated(['day','borough']).any() or set(data.borough)!=BOROUGHS
            or len(data)!=33*len(pd.date_range(data.day.min(),data.day.max()))
            or not data.holiday.isin([0,1]).all()
            or not data.groupby('day').holiday.nunique().eq(1).all()
            or not np.isfinite(data.population_2021).all() or data.population_2021.min()<=0
            or not data.groupby('borough').population_2021.nunique().eq(1).all()):
        raise ValueError('Incomplete borough-day coverage or inconsistent context')
    missing = data[TARGETS].isna()
    if (not missing.eq(missing.fires,axis=0).all().all()
            or missing.fires.groupby(data.day).nunique().max()!=1):
        raise ValueError('Partial outcome coverage')
    values = data.loc[~missing.fires,TARGETS].to_numpy(dtype=float)
    if not np.isfinite(values).all() or (values<0).any() or (values%1!=0).any():
        raise ValueError('Invalid target values')
    return data


def plan(data, previous):
    # Discard the source's last date, which may be a partial reporting day.
    latest = data.day.max()
    end = latest-DAY
    available = max(0,(end-previous).days)
    if latest<previous:
        raise ValueError('Source is older than the last completed training cutoff')
    if available<WINDOW:
        return 'WAIT_FOR_DATA',end,available
    recent = data[data.day.between(end-119*DAY,end)]
    if len(recent)!=120*33 or recent[TARGETS].isna().any().any():
        return 'WAIT_FOR_COVERAGE',end,available
    if (end-data.day.min()).days<365:
        raise ValueError('Insufficient training history')
    return 'TRAIN',end,available


def fit(f,x,task,cutoff):
    binary = TASKS[task][1]
    y = f.actual.to_numpy()
    idx = f.day<=cutoff
    start = cutoff-59*DAY
    calibration = idx & (f.day>=start)
    past = f.day<=start-2*DAY
    if calibration.sum()!=60*33 or past.sum()<180*33:
        raise ValueError('Insufficient calibration history')
    config = CONFIGS[task]
    pre = build(config,binary).fit(x[past],y[past])
    p = infer(pre,x[calibration],binary)
    if binary:
        adjustment = LogisticRegression(C=10).fit(logit(p),y[calibration])
    else:
        adjustment = float(np.quantile(abs(y[calibration]-p),.9,method='higher'))
    model = build(config,binary).fit(x[idx],y[idx])
    return dict(model=model,binary=binary,adjustment=adjustment,config=config,
                columns=list(x),train_end=str(cutoff.date()))


def predict(bundle, x):
    p = infer(bundle['model'],x,bundle['binary'])
    if bundle['binary']:
        p = bundle['adjustment'].predict_proba(logit(p))[:,1]
    if not np.isfinite(p).all() or (p<0).any():
        raise ValueError('Invalid prediction')
    return p


def train_task(data,task,end,path):
    target,binary = TASKS[task]
    counts = data.pivot(index='day',columns='borough',values=target)
    calendar = data.groupby('day').holiday.first().astype(bool)
    pop = data.groupby('borough').population_2021.first().to_dict()
    f,x = dataset(counts,binary,calendar,pop)
    start = end-(WINDOW-1)*DAY
    test = f.day.between(start,end)
    if test.sum()!=WINDOW*33:
        raise ValueError('Incomplete holdout')
    prior = fit(f,x,task,start-2*DAY)
    p = predict(prior,x[test])
    y = f.actual[test].to_numpy()
    benchmark = 'mean_28' if task=='fire_count' else 'expanding_mean'
    baseline = f.loc[test,benchmark].to_numpy()
    score = loss(y,p,binary)
    reference = loss(y,baseline,binary)
    # The final bundle uses the holdout too. Never attach the prior score as prospective evidence.
    final = fit(f,x,task,end)
    joblib.dump(final,path,compress=3)
    sample = x.iloc[-33:]
    np.testing.assert_allclose(predict(final,sample),predict(joblib.load(path),sample))
    return dict(task=task,metric='brier' if binary else 'mae',loss=score,baseline=benchmark,
                baseline_loss=reference,bias=float((p-y).mean()),rows=len(y),
                evaluation_train_end=prior['train_end'],evaluation_start=str(start.date()),
                refit_end=final['train_end'],config=json.dumps(CONFIGS[task]),
                sha256=hashlib.sha256(path.read_bytes()).hexdigest())


def run(frame,root=OUT,previous=BASE):
    root.mkdir(parents=True,exist_ok=True)
    with (root/'.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        return locked_run(validate(frame),root,previous)


def locked_run(data,root,previous):
    for done in root.glob('*/COMPLETE'):
        previous = max(previous,pd.Timestamp(done.parent.name))
    checkpoint = root/'checkpoint.txt'
    if checkpoint.exists():
        previous = max(previous,pd.Timestamp(checkpoint.read_text().strip()))
    decision,end,available = plan(data,previous)
    report = dict(decision=decision,previous=str(previous.date()),source_end=str(data.day.max().date()),
                  new_days=available,minimum_days=WINDOW,automatic_promotion=False)
    if decision=='TRAIN':
        eligible = data[data.day<=end]
        destination = root/str(end.date())
        with tempfile.TemporaryDirectory(dir=root) as temp:
            staging = Path(temp)/'result'
            staging.mkdir()
            rows = [train_task(eligible,task,end,staging/(task+'.joblib')) for task in TASKS]
            pd.DataFrame(rows).to_csv(staging/'metrics.csv',index=False)
            report.update(decision='CHALLENGERS_ONLY',cutoff=str(end.date()),
                          sklearn=sklearn.__version__,numpy=np.__version__,pandas=pd.__version__,
                          input_sha256=hashlib.sha256(eligible.to_csv(index=False).encode()).hexdigest())
            (staging/'manifest.json').write_text(json.dumps(report,indent=2)+'\n')
            (staging/'COMPLETE').touch()
            staging.rename(destination)
        next_checkpoint = root/'checkpoint.tmp'
        next_checkpoint.write_text(str(end.date())+'\n')
        next_checkpoint.replace(checkpoint)
    (root/'decision.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report))
    return report


def main():
    parser = argparse.ArgumentParser()
    sources = parser.add_mutually_exclusive_group(required=True)
    sources.add_argument('--input',type=Path)
    sources.add_argument('--export',type=Path)
    sources.add_argument('--frozen-check',action='store_true')
    args = parser.parse_args()
    if args.export:
        export(args.export)
        return
    if args.frozen_check:
        report = run(local_data(),OUT/'checks')
    else:
        report = run(pd.read_csv(args.input))
    if os.environ.get('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'],'a') as stream:
            print('decision='+report['decision'],file=stream)
            print('cutoff='+report.get('cutoff',report['previous']),file=stream)


if __name__=='__main__':
    main()
