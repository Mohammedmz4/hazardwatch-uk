"""Build an isolated public asset from the frozen London research outputs."""
import json
import sys
from pathlib import Path

import pandas as pd

from .london import RUN, OUT, TASKS, BOROUGHS, boundaries


def build(folder):
    folder.mkdir(parents=True,exist_ok=True)
    replay = pd.read_csv(RUN/'replay-2026-11-01-holiday-no.csv')
    if len(replay)!=33 or set(replay.borough)!=BOROUGHS or not replay.day.eq('2026-11-01').all():
        raise ValueError('Unexpected replay coverage')
    for task,(_,binary) in TASKS.items():
        values = replay[task+('_calibrated' if binary else '_expected')]
        if not values.between(0,1 if binary else 10000).all():
            raise ValueError('Invalid replay value')
        replay[task] = values
    metrics = pd.read_csv(OUT/'historical.csv')
    if (len(metrics)!=4 or set(metrics.task)!=set(TASKS) or
            not metrics.scope.eq('historical').all() or not metrics.source.eq(RUN.name).all()):
        raise ValueError('Expected four historical metrics from the replay experiment')
    payload = dict(paths=boundaries(),refresh=True,online=True,live=[],scores=[],feeds={},
                   updated='Connecting',through='2026-10-30',
                   status='Historical replay for 1 November 2026. No live incident forecast.',
                   replay=replay[['borough',*TASKS]].to_dict('records'),
                   metrics=metrics[['task','first','last','mae','brier','status','review_windows']]
                   .fillna('').to_dict('records'))
    page = Path(__file__).with_name('london.html').read_text()
    page = page.replace('Next-day incident outlook','London incident research')
    page = page.replace('__DATA__',json.dumps(payload,allow_nan=False).replace('<',r'\u003c'))
    (folder/'index.html').write_text(page)
    (folder/'_headers').write_text("""/*
  X-Content-Type-Options: nosniff
  Referrer-Policy: no-referrer
  X-Frame-Options: DENY
  X-Robots-Tag: noindex
  Content-Security-Policy: default-src 'none'; connect-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'
""")


if __name__=='__main__':
    build(Path(sys.argv[1]))
