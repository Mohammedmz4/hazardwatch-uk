"""Offline one-date forecast from a trusted local Phase 4 model bundle."""
import argparse
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn

from .forecast import load_counts
from .phase4_data import population_lookup
from .experiments import DAY, ROOT, TASKS, dataset, infer, logit


def replay_inputs(bundle, counts, population, date, holiday, weather=None):
    """Build one design row per borough, with no actual D-1 or D observations."""
    date = pd.Timestamp(date)
    cutoff = date - 2*DAY
    if pd.Timestamp(bundle['train_end']) > cutoff:
        raise ValueError('Model trained after forecast cutoff')
    history = counts.loc[:cutoff]
    if (len(history) < 30 or history.index[-1] != cutoff
            or not history.index.equals(pd.date_range(history.index[0],cutoff))
            or history.tail(28).isna().any().any()):
        raise ValueError('Need complete recent history through D-2')
    # The retrospective builder needs a target to keep the row. Its value is
    # discarded. D-1 remains missing and all lagged inputs end at D-2.
    expanded = history.reindex(pd.date_range(history.index[0],date,name='day'))
    expanded.loc[date] = 0
    calendar = pd.Series(False,index=expanded.index)
    calendar.loc[date] = holiday
    binary = bundle['binary']
    f,x = dataset(expanded,binary,calendar,population)
    rows = f.day == date
    keys = f.loc[rows,['day','borough']].reset_index(drop=True)
    x = x[rows].reset_index(drop=True)
    if weather is not None:
        from .forecast_weather import as_of_weather
        x = x.join(as_of_weather(weather,keys))
    if rows.sum() != history.shape[1] or list(x) != bundle['columns']:
        raise ValueError('Model schema or borough coverage mismatch')
    return keys, x


def forecast_date(bundle, counts, population, date, holiday, weather=None):
    output, x = replay_inputs(bundle, counts, population, date, holiday, weather)
    binary = bundle['binary']
    prediction = infer(bundle['model'], x, binary)
    adjustment = bundle['adjustment']
    if binary:
        output['probability'] = prediction
        output['calibrated'] = adjustment.predict_proba(logit(prediction))[:,1]
    else:
        output['expected'] = prediction
        output['lower'] = np.maximum(0,np.ceil(prediction-adjustment))
        output['upper'] = np.floor(prediction+adjustment)
    return output.reset_index(drop=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('date',type=pd.Timestamp)
    parser.add_argument('--holiday',choices=('yes','no'),required=True)
    parser.add_argument('--run',type=Path)
    parser.add_argument('--weather',type=Path)
    args = parser.parse_args()
    weather = pd.read_csv(args.weather) if args.weather else None
    run = args.run or max(p.parent for p in ROOT.glob('*/COMPLETE'))
    meta = json.loads((run/'run.json').read_text())
    if meta['sklearn'] != sklearn.__version__:
        raise ValueError('Use the original scikit-learn version')
    population = population_lookup()
    results = []
    for task,(target,_) in TASKS.items():
        bundle = joblib.load(run/task/'model.joblib')
        frame = forecast_date(bundle,load_counts(target),population,args.date,args.holiday=='yes',weather)
        results.append(frame.set_index(['day','borough']).add_prefix(task+'_'))
    combined = pd.concat(results,axis=1)
    if len(combined)!=33 or not np.isfinite(combined).all().all():
        raise ValueError('Incomplete replay')
    path = run/f'replay-{args.date.date()}-holiday-{args.holiday}.csv'
    combined.to_csv(path)
    print(path)


if __name__ == '__main__':
    main()
