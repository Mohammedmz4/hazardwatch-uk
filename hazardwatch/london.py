"""Local London research snapshot and prospective next-day archive."""
from pathlib import Path
import argparse
import json
import os
import subprocess
import tempfile
import threading

from .phase4_data import SOURCE

import joblib
import pandas as pd

from .challenge import EXTENDED, validate_vintage
from .experiments import ROOT, TASKS, DATA
from .performance import OUT, align, assess
from .replay import forecast_date
from .retrain import BOROUGHS, DAY, TARGETS, export, validate

HOME = DATA/'london'
RUN = ROOT/EXTENDED
QUERIES = {
    'weather': '''SELECT h.kind,h.locations,h.status,h.available_utc,
        (SELECT e.reason FROM wx_errors e WHERE e.kind=h.kind
         AND (h.available_utc IS NULL OR e.recorded_utc>h.available_utc)
         ORDER BY e.id DESC LIMIT 1) AS latest_error FROM wx_health h''',
    'environment': '''SELECT h.kind,h.label,h.status,h.error,h.latest_utc,r.reading,h.unit
        FROM env_health h LEFT JOIN env_readings r
        ON h.measure=r.measure AND r.observed_utc=h.latest_utc ORDER BY h.kind,h.label''',
    'floods': '''SELECT s.status,s.fetched_utc,a.level,a.description
        FROM ea_status s LEFT JOIN ea_active a ON 1 ORDER BY a.level''',
}


def feeds():
    result = {}
    for name, query in QUERIES.items():
        try:
            raw = subprocess.check_output(
                ['npx','--yes','--offline','wrangler@4','d1','execute','hazardwatch-'+name,
                 '--remote','--json','--command',query], timeout=40, stdin=subprocess.DEVNULL)
            result[name] = json.loads(raw)[0]['results']
            print(name, len(result[name]), 'rows', flush=True)
            if name=='weather':
                for row in result[name]:
                    print(row['kind'],row['status'],row['locations'],row.get('latest_error') or '',flush=True)
            continue
        except subprocess.TimeoutExpired:
            reason = 'Wrangler timed out after 40 seconds'
        except subprocess.CalledProcessError as exc:
            reason = f'Wrangler exited with code {exc.returncode}'
            try:
                error = json.loads(exc.output).get('error', {})
                reason = error.get('text') or error.get('message') or reason
            except (AttributeError, ValueError):
                pass
        except OSError as exc:
            reason = str(exc)
        except (ValueError, KeyError, IndexError, TypeError):
            reason = 'Unexpected Wrangler JSON response'
        print(f'Could not read {name} ({reason})', flush=True)
        result[name] = None
    return result


def readiness(data, now):
    today = now.tz_convert('Europe/London').tz_localize(None).normalize()
    # The latest source date may be incomplete.
    history = data[data.day < min(today, data.day.max())]
    recent = history[history.day >= today-30*DAY]
    if len(recent)!=30*33 or recent[TARGETS].isna().any().any():
        return 'Waiting for complete incident history through '+str((today-DAY).date())
    if now.tz_convert('Europe/London').hour >= 18:
        return 'The 18:00 London issue window has closed'
    return None


def predict(data, day, holiday, models):
    from .registry import digest
    population = data.groupby('borough').population_2021.first().to_dict()
    frames = []
    for task,(target,binary) in TASKS.items():
        model = models[task]
        path = RUN/task/'model.joblib'
        if digest(path)!=model.tags['bundle_sha256']:
            raise ValueError('Bundle does not match registry version 1')
        counts = data.pivot(index='day',columns='borough',values=target)
        frame = forecast_date(joblib.load(path),counts,population,day,holiday)
        frame['prediction'] = frame['calibrated' if binary else 'expected']
        frame['task'] = task
        frame['model_uri'] = f'models:/{model.name}/{model.version}'
        frames.append(frame)
    return pd.concat(frames,ignore_index=True)


def monitor(data, archives, models):
    forecasts = pd.concat(archives,ignore_index=True)
    rows = []
    today = pd.Timestamp.now(tz='Europe/London').tz_localize(None).normalize()
    for task,(target,binary) in TASKS.items():
        f = forecasts[forecasts.task==task].copy()
        validate_vintage(f,models[task],task)
        y = data.loc[data.day < min(today,data.day.max()),['day','borough',target]].copy()
        if binary:
            y[target] = y[target].clip(upper=1)
        # Evaluate each uninterrupted issue period separately.
        dates = pd.to_datetime(f.day)
        blocks = dates.sort_values().diff().gt(pd.Timedelta(days=1)).cumsum()
        for _,group in f.groupby(blocks):
            joined,coverage = align(group,y.rename(columns={target:'actual'}),BOROUGHS,binary)
            status,stats,_ = assess(joined,coverage,binary)
            rows.append(dict(task=task,status=status,first=str(coverage.index.min().date()),
                             last=str(coverage.index.max().date()),**stats))
    return rows


def prospective(data, holiday):
    now = pd.Timestamp.now(tz='Europe/London')
    day = now.tz_localize(None).normalize()+DAY
    path = HOME/f'issued-{day.date()}.csv'
    reason = readiness(data,now)
    if not reason and holiday is None:
        reason = 'Confirm the target holiday flag before issuing'
    if not list(HOME.glob('issued-*.csv')) and reason:
        return reason,[],[]
    from mlflow import MlflowClient
    client = MlflowClient(tracking_uri='sqlite:///'+str(ROOT/'mlflow.db'))
    models = {k:client.get_model_version('hazardwatch-london-'+k.replace('_','-'),'1') for k in TASKS}
    if not path.exists() and not reason:
        frame = predict(data,day,holiday=='yes',models)
        frame['holiday'] = holiday
        frame['recorded_utc'] = pd.Timestamp.now(tz='UTC').isoformat()
        monitor(data,[frame],models)
        with tempfile.TemporaryDirectory(dir=HOME) as tmp:
            staged = Path(tmp)/'issue.csv'
            frame.to_csv(staged,index=False)
            os.link(staged,path)
    archives = [pd.read_csv(p) for p in sorted(HOME.glob('issued-*.csv'))]
    scores = monitor(data,archives,models)
    if path.exists():
        latest = pd.read_csv(path).pivot(index='borough',columns='task',values='prediction')
        return 'Archived research forecast for '+str(day.date()),latest.reset_index().to_dict('records'),scores
    return reason,[],scores


def boundaries():
    rows = json.JSONDecoder().raw_decode(SOURCE.read_text().split('const data=',1)[1])[0]['boroughs']
    paths = {row['borough']:row['path'] for row in rows}
    if len(rows)!=33 or set(paths)!=BOROUGHS or not all(paths.values()):
        raise ValueError('Expected London boundaries for all 33 boroughs')
    return paths


def snapshot():
    return dict(feeds=feeds(), updated=pd.Timestamp.now(tz='Europe/London').strftime('%d %b %Y · %H:%M %Z'))


def serve(dest, initial, refresh):
    from http.server import BaseHTTPRequestHandler, HTTPServer

    current = initial
    stop = threading.Event()

    def update():
        nonlocal current
        while not stop.wait(300):
            current = snapshot()

    class Dashboard(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == '/feeds.json':
                body = json.dumps(current).encode()
                mime = 'application/json'
            elif self.path in ('/', '/index.html'):
                body = dest.read_bytes()
                mime = 'text/html'
            else:
                return self.send_error(404)
            self.send_response(200)
            self.send_header('Content-Type',mime+'; charset=utf-8')
            self.send_header('Cache-Control','no-store')
            self.send_header('Content-Length',str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    with HTTPServer(('127.0.0.1',8765), Dashboard) as server:
        if refresh:
            threading.Thread(target=update, daemon=True).start()
        print('Open http://127.0.0.1:8765  ·  Ctrl+C to stop',flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            stop.set()


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--offline',action='store_true')
    parser.add_argument('--serve',action='store_true')
    mode.add_argument('--neon',action='store_true')
    parser.add_argument('--holiday',choices=['yes','no'])
    args = parser.parse_args()
    HOME.mkdir(exist_ok=True)
    if args.neon:
        with tempfile.TemporaryDirectory() as tmp:
            source = os.path.join(tmp,'counts.csv')
            export(source)
            data = validate(pd.read_csv(source))
        status,live,scores = prospective(data,args.holiday)
        through = data.day.max().date()
    else:
        through = pd.read_csv(DATA/'phase3/daily.csv').day.max()
        status,live,scores = 'Local incident snapshot only. Current counts required for a new forecast.',[],[]
    replay = pd.read_csv(RUN/'replay-2026-11-01-holiday-no.csv')
    for task,(_,binary) in TASKS.items():
        replay[task] = replay[task+('_calibrated' if binary else '_expected')]
    initial = snapshot() if not args.offline else dict(feeds={}, updated='Offline')
    payload = dict(paths=boundaries(),refresh=args.serve and not args.offline,status=status,through=str(through),live=live,scores=scores,
                   replay=replay.to_dict('records'),**initial,
                   metrics=pd.read_csv(OUT/'historical.csv').fillna('').to_dict('records'))
    page = (DATA.parent/'hazardwatch/london.html').read_text()
    dest = HOME/'index.html'
    dest.write_text(page.replace('__DATA__',json.dumps(payload,allow_nan=False).replace('<',r'\u003c')))
    print(status, dest.as_uri())
    if args.serve:
        try:
            serve(dest,initial,payload['refresh'])
        except OSError as error:
            print("Local server unavailable", error, "Open the HTML file directly.")


if __name__=='__main__':
    main()
