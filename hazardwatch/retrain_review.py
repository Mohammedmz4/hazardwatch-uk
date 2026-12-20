"""Verify a completed challenger directory and log its evidence, without loading models."""
import argparse
import hashlib
import json
from pathlib import Path

from mlflow import MlflowClient
import pandas as pd

from .retrain import TASKS, OUT, ROOT, BASE, DAY, WINDOW


def review(folder):
    manifest = json.loads((folder/'manifest.json').read_text())
    metrics = pd.read_csv(folder/'metrics.csv')
    end = pd.Timestamp(manifest['cutoff'])
    if (not (folder/'COMPLETE').is_file() or manifest['decision']!='CHALLENGERS_ONLY'
            or manifest['automatic_promotion'] is not False or len(metrics)!=len(TASKS)
            or set(metrics.task)!=set(TASKS) or not metrics.rows.eq(33*WINDOW).all()
            or not metrics.refit_end.eq(manifest['cutoff']).all()
            or not pd.to_datetime(metrics.evaluation_start).eq(end-(WINDOW-1)*DAY).all()
            or not pd.to_datetime(metrics.evaluation_train_end).eq(end-(WINDOW+1)*DAY).all()):
        raise ValueError('Invalid retraining evidence')
    for row in metrics.itertuples():
        if hashlib.sha256((folder/(row.task+'.joblib')).read_bytes()).hexdigest()!=row.sha256:
            raise ValueError('Bundle hash mismatch')
    db = ROOT/'mlflow.db'
    if not db.is_file():
        raise FileNotFoundError(db)
    client = MlflowClient(tracking_uri='sqlite:///'+str(db))
    name = 'hazardwatch-retraining'
    exp = client.get_experiment_by_name(name)
    exp_id = exp.experiment_id if exp else client.create_experiment(
        name,artifact_location=(OUT/'artifacts').as_uri())
    scope = 'historical-rehearsal' if end<=BASE or pd.Timestamp(manifest['previous'])<BASE else 'challenger'
    key = hashlib.sha256((folder/'manifest.json').read_bytes()+(folder/'metrics.csv').read_bytes()).hexdigest()
    prior = client.search_runs([exp_id],filter_string=(
        f"tags.evidence_id = '{key}' and attributes.status = 'FINISHED'"))
    if prior:
        return prior[0].info.run_id
    run_id = client.create_run(exp_id,run_name=f"{scope} · {end.date()}",
        tags={'scope':scope,'evidence_id':key,'promotion':'disabled'}).info.run_id
    try:
        for field,value in manifest.items():
            client.log_param(run_id,field,value)
        for row in metrics.itertuples():
            for field in ('loss','baseline_loss','bias'):
                client.log_metric(run_id,row.task+'_'+field,float(getattr(row,field)))
        for filename in ('metrics.csv','manifest.json'):
            client.log_artifact(run_id,str(folder/filename))
    except Exception:
        client.set_terminated(run_id,status='FAILED')
        raise
    client.set_terminated(run_id)
    return run_id


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('folder',type=Path)
    print(review(parser.parse_args().folder))
