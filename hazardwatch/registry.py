"""Register verified Phase 4 research bundles in the local MLflow registry."""
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from urllib.parse import urlparse, unquote

import joblib
import mlflow
from mlflow import MlflowClient
from mlflow.exceptions import MlflowException
import numpy as np
import pandas as pd

from .experiments import ROOT, TASKS
from .phase4_data import local_data, prepare
from .replay import replay_inputs

RUN = '20261220T155157Z'
WRAPPER = Path(__file__).with_name('registry_model.py')
PACKAGES = ['mlflow', 'scikit-learn', 'numpy', 'pandas', 'scipy', 'joblib']


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(model, x, expected):
    actual = model.predict(x)
    if list(actual) != list(expected) or len(actual) != len(expected):
        raise ValueError('Prediction schema mismatch')
    np.testing.assert_allclose(actual, expected, atol=1e-9, rtol=0, equal_nan=False)


def find_version(client, name, run_id, identity):
    matches = [v for v in client.search_model_versions(f"name='{name}'")
               if v.run_id == run_id and v.tags.get('identity') == identity]
    if len(matches) > 1:
        raise ValueError(f'Duplicate model versions for {name}')
    return matches[0] if matches else None


def register(client, name, source, tags, x, expected):
    run_id = source.info.run_id
    path = Path(unquote(urlparse(source.info.artifact_uri).path))/'model.joblib'
    if digest(path) != tags['bundle_sha256']:
        raise ValueError('MLflow and Phase 4 bundles differ')
    requirements = [f'{pkg}=={version(pkg)}' for pkg in PACKAGES]
    identity = hashlib.sha256(json.dumps([tags, requirements],sort_keys=True).encode()).hexdigest()
    tags['identity'] = identity
    try:
        client.get_registered_model(name)
    except MlflowException as error:
        if error.error_code != 'RESOURCE_DOES_NOT_EXIST':
            raise
        client.create_registered_model(name, description='London next-day borough attendances. Research only.')
    entry = find_version(client, name, run_id, identity)
    if entry is None:
        folder = 'registry/'+identity
        with TemporaryDirectory() as temp:
            package = Path(temp)/'model'
            mlflow.pyfunc.save_model(path=str(package), python_model=str(WRAPPER),
                artifacts={'bundle':str(path)}, pip_requirements=requirements,
                signature=mlflow.models.infer_signature(x,expected), metadata=tags)
            verify(mlflow.pyfunc.load_model(str(package)),x,expected)
            client.log_artifacts(run_id, str(package), artifact_path=folder)
        uri = source.info.artifact_uri.rstrip('/')+'/'+folder
        entry = client.create_model_version(name,uri,run_id=run_id,tags=tags,
            description='Research candidate. Historical backtest scores describe quarterly reselection.')
    uri = f'models:/{name}/{entry.version}'
    verify(mlflow.pyfunc.load_model(uri),x,expected)
    # Never move a pre-existing alias on bootstrap or replay.
    if 'candidate' not in client.get_registered_model(name).aliases:
        client.set_registered_model_alias(name,'candidate',entry.version)
    alias = client.get_registered_model(name).aliases['candidate']
    if str(alias)==str(entry.version):
        verify(mlflow.pyfunc.load_model(f'models:/{name}@candidate'),x,expected)
    return dict(name=name, version=entry.version, run_id=run_id, uri=uri,
                candidate_version=alias, rows=len(x), **tags)


def main():
    db = ROOT/'mlflow.db'
    run = ROOT/RUN
    meta = json.loads((run/'run.json').read_text())
    if not db.is_file() or not (run/'COMPLETE').exists() or not meta['extended']:
        raise ValueError('Expected the completed Phase 4 extended run and local tracking database')
    if version('scikit-learn') != meta['sklearn']:
        raise ValueError('Use the Phase 4 training environment')
    out = ROOT.parents[1]/'phase5'
    out.mkdir(exist_ok=True)
    backup = out/'pre-registry.sqlite'
    if not backup.exists():
        with sqlite3.connect(db.as_uri()+'?mode=ro',uri=True) as src, sqlite3.connect(backup) as dest:
            src.backup(dest)
    uri = 'sqlite:///'+str(db)
    mlflow.set_tracking_uri(uri)
    mlflow.set_registry_uri(uri)
    client = MlflowClient()
    experiment = client.get_experiment_by_name('hazardwatch-london')
    sources = client.search_runs([experiment.experiment_id],filter_string="attributes.status = 'FINISHED'")
    replay = pd.read_csv(run/'replay-2026-11-01-holiday-no.csv').set_index('borough')
    matrices, _, pop = prepare(local_data())
    results = []
    for task,(target,binary) in TASKS.items():
        source, = [s for s in sources if s.info.run_name==RUN+'-'+task]
        path = run/task/'model.joblib'
        b = joblib.load(path)
        if b['binary'] != binary or b['train_end'] != meta['snapshot']:
            raise ValueError('Target or training cutoff mismatch')
        keys,x = replay_inputs(b,matrices[target],pop,'2026-11-01',False)
        expected = replay.loc[keys.borough].filter(regex=f'^{task}_').reset_index(drop=True)
        expected.columns = expected.columns.str.removeprefix(task+'_')
        tags = dict(task=task, training_run=RUN, cutoff=b['train_end'], horizon='next_day',
                    validation='historical_only', weather='false', family=b['config'][0],
                    bundle_sha256=digest(path), wrapper_sha256=digest(WRAPPER),
                    training_source_sha256=digest(run/'experiments.py'))
        name = 'hazardwatch-london-'+task.replace('_','-')
        row = register(client,name,source,tags,x.astype(float),expected)
        print(row['uri'],row['rows'],'rows verified',flush=True)
        results.append(row)
    temp = out/'registry.json.tmp'
    temp.write_text(json.dumps(results,indent=2)+'\n')
    os.replace(temp,out/'registry.json')


if __name__=='__main__':
    main()
