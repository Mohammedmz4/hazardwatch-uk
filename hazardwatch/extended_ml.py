"""Optional extra trials, explanations and local tracking for Phase 4."""
import shutil

import lightgbm
import mlflow
import numpy as np
import optuna
import pandas as pd
import shap
import xgboost

from .experiments import ROOT, SEED


def booster(name, params, binary):
    if name == 'xgb':
        cls = xgboost.XGBClassifier if binary else xgboost.XGBRegressor
        objective = 'binary:logistic' if binary else 'count:poisson'
        return cls(objective=objective, tree_method='hist', random_state=SEED,
                   n_jobs=1, **params)
    if name == 'lgbm':
        cls = lightgbm.LGBMClassifier if binary else lightgbm.LGBMRegressor
        return cls(objective='binary' if binary else 'poisson', random_state=SEED,
                   verbosity=-1, n_jobs=1, **params)
    raise ValueError(name)


def search(evaluate):
    for family in ('xgb', 'lgbm'):
        def objective(trial):
            depth = trial.suggest_int('max_depth', 2, 6)
            params = dict(max_depth=depth, n_estimators=trial.suggest_int('trees', 40, 160, step=20),
                          learning_rate=trial.suggest_float('learning_rate', 0.015, 0.15, log=True),
                          reg_lambda=trial.suggest_float('reg_lambda', 0.1, 30, log=True))
            if family == 'lgbm':
                params['num_leaves'] = 2**depth
            return evaluate((family, params))

        sampler = optuna.samplers.TPESampler(seed=SEED, n_startup_trials=5)
        study = optuna.create_study(direction='minimize', sampler=sampler)
        study.optimize(objective, n_trials=12)


def explain(model, x, out, origin, train):
    # Use a training-only background supplied from the fitted model's fold.
    sample = x.sample(n=min(64,len(x)), random_state=SEED)
    binary = hasattr(model,'predict_proba')
    def prediction(values):
        frame = pd.DataFrame(values,columns=x.columns)
        return model.predict_proba(frame)[:,1] if binary else model.predict(frame)
    explainer = shap.Explainer(prediction, train, algorithm='permutation', seed=SEED)
    result = explainer(sample, max_evals=4*len(x.columns)+1)
    pd.DataFrame({'feature':x.columns, 'mean_abs_shap':np.abs(result.values).mean(axis=0)}
                 ).to_csv(out/f'shap-{origin.date()}.csv',index=False)


def track(out, meta):
    shutil.copy(__file__,out/'extended_ml.py')
    mlflow.set_tracking_uri(f"sqlite:///{ROOT / 'mlflow.db'}")
    name = 'hazardwatch-london'
    experiment = mlflow.get_experiment_by_name(name)
    if experiment is None:
        mlflow.create_experiment(name, artifact_location=(ROOT/'artifacts').as_uri())
    mlflow.set_experiment(name)
    for task in sorted(p for p in out.iterdir() if p.is_dir()):
        with mlflow.start_run(run_name=f'{out.name}-{task.name}'):
            mlflow.log_params(dict(meta,task=task.name))
            summary = pd.read_csv(task/'metrics.csv')
            selected = summary[(summary.group=='all') & (summary.model=='selected')].iloc[0]
            mlflow.log_metrics(selected.drop(['group','label','model']).dropna().astype(float).to_dict())
            mlflow.log_artifacts(str(task))
