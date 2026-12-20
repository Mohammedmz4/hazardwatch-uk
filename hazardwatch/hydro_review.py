"""Screen saved Hydrology candidates, keeping original flags and series separate."""
import argparse
import csv
import hashlib
from datetime import date, datetime, timedelta
import json
import math

import requests

from .gauge_archive import ROOT, FIRST, LAST, SAMPLE
from .hydrology import API, get, identifier

FOLDER = ROOT/'hydrology'


def acceptable(row):
    value = row.get('value')
    return (type(value) in (int,float) and math.isfinite(value)
            and row.get('quality')=='Good'
            and row.get('completeness') in (None,'Complete')
            and all(str(row.get(k,0)) in ('0','0.0') for k in ('missing','invalid')))


def screen(items,meta,day,site,archive):
    period = site['period']
    if meta.get('unitName')!=site['unit'] or meta.get('period')!=period:
        raise ValueError('Unexpected unit or sample period')
    statistic = meta['valueStatistic']['label']
    expected = ('total' if site['kind']=='rainfall' else
                'mean' if '-Mean-' in site['measure'] else 'instantaneous')
    values = {}
    for row in items:
        if identifier(row['measure'])!=meta['notation'] or row['date']!=day.isoformat():
            raise ValueError('Unexpected station or date')
        if not acceptable(row) or (site['kind']=='rainfall' and row['value']<0):
            continue
        t = datetime.fromisoformat(row['dateTime'])
        if t.date()!=day or t.microsecond or (t.hour*3600+t.minute*60+t.second)%period:
            continue
        key = t.strftime('%Y-%m-%dT%H:%M:%SZ')
        if key in values and values[key]!=row['value']:
            raise ValueError('Conflicting readings')
        values[key] = row['value']
    # Wall-clock comparison only. Hydrology timestamps can omit the UTC offset.
    common = values.keys() & archive.keys()
    exact = sum(values[k]==archive[k] for k in common)
    return dict(day=day,station=meta['station']['label'],series=meta['notation'],
                statistic=statistic,live_statistic=expected,rows=len(items),
                good_slots=len(values),expected_slots=86400//period,
                incomplete=sum(r.get('completeness')=='Incomplete' for r in items),
                unchecked=sum(r.get('quality')=='Unchecked' for r in items),
                suspect=sum(r.get('quality')=='Suspect' for r in items),
                shared_clock_slots=len(common),equal_values=exact)


def retrieve(session,meta,days):
    measure=meta['notation']
    if all((FOLDER/f'{measure}-{day}.json').exists() for day in days):
        return
    items=get(session,'data/readings',measure=measure,**{
        'mineq-date':days[0].isoformat(),'maxeq-date':days[-1].isoformat()})
    grouped={d.isoformat():[] for d in days}
    for row in items:
        if identifier(row['measure'])!=measure or row['date'] not in grouped:
            raise ValueError('Unexpected Hydrology query result')
        grouped[row['date']].append(row)
    for day,rows in grouped.items():
        path=FOLDER/f'{measure}-{day}.json'
        if rows and not path.exists():
            tmp=path.with_suffix('.part')
            tmp.write_text(json.dumps(dict(source=API,metadata=meta,items=rows,
                                           purpose='retrospective candidate only')))
            tmp.replace(path)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--start',type=date.fromisoformat)
    parser.add_argument('--end',type=date.fromisoformat)
    args=parser.parse_args()
    if not args.start and not args.end:
        days=SAMPLE
    elif args.start and args.end and FIRST<=args.start<=args.end<=LAST:
        days=[args.start+timedelta(days=n) for n in range((args.end-args.start).days+1)]
    else:
        parser.error('Supply both dates inside the incident history')
    manifest=(ROOT/'stations.json').read_bytes()
    archive=ROOT/'archive'/hashlib.sha256(manifest).hexdigest()[:16]
    sites=json.loads(manifest)
    series={}
    for day in SAMPLE:
        for p in sorted(FOLDER.glob(f'*-{day}.json')):
            meta=json.loads(p.read_text())['metadata']
            if p.name!=f"{meta['notation']}-{day}.json":
                raise ValueError('Unexpected filename')
            series[meta['notation']]=meta
    if not series:
        parser.error('Run bash deploy/backfill --hydrology first')
    results=[]
    with requests.Session() as session:
        for key,meta in series.items():
            site,=[s for s in sites if s['station']==meta['station']['stationReference']
                   and s['unit']==meta['unitName']]
            if args.start:
                for i in range(0,len(days),4):
                    print(meta['station']['label'],days[i],flush=True)
                    retrieve(session,meta,days[i:i+4])
            counts=[]
            for day in days:
                path=FOLDER/f'{key}-{day}.json'
                rows=json.loads(path.read_text())['items'] if path.exists() else []
                other=archive/f'{day}.json'
                readings=json.loads(other.read_text())['readings'][site['measure']] if other.exists() else {}
                result=screen(rows,meta,day,site,readings)
                results.append(result)
                counts.append(result['good_slots'])
            print(result['station'],sum(n==result['expected_slots'] for n in counts),
                  'complete days out of',len(days),'·',result['statistic'],'vs live',result['live_statistic'])
    report=FOLDER/('quality-sample.csv' if not args.start else f'quality-{days[0]}-{days[-1]}.csv')
    with report.open('w',newline='') as out:
        writer=csv.DictWriter(out,fieldnames=results[0])
        writer.writeheader()
        writer.writerows(results)
    print(report)


if __name__=='__main__':
    main()
