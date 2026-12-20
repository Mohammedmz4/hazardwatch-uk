"""Audit completed Phase 4 experiments and export an offline review notebook."""
import argparse
import base64
from contextlib import redirect_stdout
from html import escape
from io import BytesIO, StringIO
from pathlib import Path

import nbformat as nb
import numpy as np
import pandas as pd

from .experiments import ROOT, TASKS, SEED


def audit(run):
    for task, (_,binary) in TASKS.items():
        folder = run / task
        pred = pd.read_csv(folder/'predictions.csv', parse_dates=['day'])
        assert not pred.duplicated(['day','borough']).any()
        assert pred.groupby('day').borough.nunique().eq(33).all()
        dates = pd.date_range('2025-11-01','2026-10-30')
        assert pd.DatetimeIndex(pred.day.unique()).equals(dates)
        assert np.isfinite(pred.selected).all() and pred.selected.min() >= 0
        if binary:
            assert pred.selected.max() <= 1 and pred.calibrated.between(0,1).all()
        else:
            assert (pred.lower <= pred.upper).all()
        trials = pd.read_csv(folder/'trials.csv',parse_dates=['origin','train_end','start','end'])
        assert (trials.start-trials.train_end).dt.days.min() >= 2
        assert (trials.origin-trials.end).dt.days.min() >= 2
        assert trials.origin.nunique() == 5 and trials.score.notna().all()
        assert (folder/'model.joblib').stat().st_size > 0


def compare(pred, binary, reference, block=14, repeats=2000):
    """Paired circular block bootstrap. Preserve dependence across boroughs."""
    def daily_loss(name):
        residual = pred[name]-pred.actual
        values = residual**2 if binary else residual.abs()
        return values.groupby(pred.day).mean().to_numpy()
    delta = daily_loss('selected')-daily_loss(reference)
    rng = np.random.default_rng(SEED)
    starts = rng.integers(len(delta),size=(repeats,int(np.ceil(len(delta)/block))))
    ids = (starts[:,:,None]+np.arange(block)) % len(delta)
    means = delta[ids.reshape(repeats,-1)[:,:len(delta)]].mean(axis=1)
    low, high = np.quantile(means,[.025,.975])
    return dict(reference=reference,delta=delta.mean(),low=low,high=high)


def render(run):
    audit(run)
    source = Path(__file__).resolve().parents[1]/'notebooks/phase4/evaluation.ipynb'
    book = nb.read(source,4)
    page = ['''<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>HazardWatch UK · Forecast evaluation</title><style>
body{margin:auto;max-width:1050px;background:#f3f6f9;color:#142c42;padding:3vw;font:16px/1.55 system-ui}
header{background:#102c47;color:white;padding:26px;border-top:5px solid #1aa398}
section{background:white;padding:1em 1.5em;margin:18px 0;overflow:auto}
table{border-collapse:collapse;font-size:14px;font-variant-numeric:tabular-nums}
td,th{padding:6px 10px;text-align:right;border-bottom:1px solid #d4e2e8}
th{color:#00665f}tr:nth-child(even){background:#f1f7fa}img{max-width:100%}
h1,h2{line-height:1.2}pre{white-space:pre-wrap}</style>
<header>HAZARDWATCH UK &nbsp; / &nbsp; PHASE 04<h1>Next-day attendance forecasts</h1>'''
            +escape(run.name)+' · London · Historical evaluation</header>']
    scope = {'run':run}
    index = 0
    for cell in book.cells:
        if cell.cell_type == 'markdown':
            title, _, body = cell.source.partition('\n')
            page.append('<section><h2>'+escape(title.strip('# '))+'</h2>'+escape(body)+'</section>')
            continue
        index += 1
        cell.execution_count = index
        cell.outputs = []
        def display(value):
            if isinstance(value,pd.DataFrame):
                html = value.to_html(border=0)
                data = {'text/html':html,'text/plain':value.to_string()}
            else:
                buf = BytesIO()
                value.savefig(buf,format='png',dpi=130,bbox_inches='tight')
                image = base64.b64encode(buf.getvalue()).decode()
                html = f'<img alt="Forecast evaluation chart" src="data:image/png;base64,{image}">'
                data = {'image/png':image}
            page.append('<section>'+html+'</section>')
            cell.outputs.append(nb.v4.new_output('display_data',data=data))
        scope['display'] = display
        stream = StringIO()
        with redirect_stdout(stream):
            exec(compile(cell.source,str(source),'exec'),scope)
        if stream.getvalue():
            cell.outputs.append(nb.v4.new_output('stream',name='stdout',text=stream.getvalue()))
            page.append('<pre>'+escape(stream.getvalue())+'</pre>')
    nb.validate(book)
    nb.write(book,run/'evaluation.ipynb')
    (run/'index.html').write_text(''.join(page)+'</html>')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('run',nargs='?',type=Path)
    args = parser.parse_args()
    target = args.run or max(p.parent for p in ROOT.glob('*/COMPLETE'))
    render(target)
    print(target/'index.html')
