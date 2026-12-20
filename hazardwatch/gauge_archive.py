"""Retrospective London coverage from EA daily archives. No issue-time claims."""
import argparse
import csv
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path
import time

import requests

BASE = 'https://environment.data.gov.uk/flood-monitoring/archive'
FIRST, LAST = date(2023,11,1), date(2026,10,30)
SAMPLE = [FIRST, date(2025,5,1), LAST]
ROOT = Path('data/environment')


def select(stream, day, measures):
    reader = csv.reader(stream)
    header = [s.strip().lstrip('\ufeff') for s in next(reader,[])]
    if not {'dateTime','measure','value'} <= set(header):
        raise ValueError(f'Unexpected EA header {header[:4]}')
    t,m,v = [header.index(k) for k in ('dateTime','measure','value')]
    data = {key:{} for key in measures}
    bad = {key:0 for key in measures}
    total = 0
    for row in reader:
        if not row:
            continue
        if len(row)!=len(header):
            raise ValueError('Incomplete archive row')
        total += 1
        key = row[m].strip().rstrip('/').rsplit('/',1)[-1]
        if key not in data:
            continue
        raw = row[t].strip()
        when = datetime.fromisoformat(raw.replace('Z','+00:00'))
        if when.tzinfo is None:
            raise ValueError(f'Archive timestamp needs a timezone: {raw}')
        when = when.astimezone(timezone.utc)
        if when.date()!=day:
            raise ValueError(f'Unexpected date in {day} archive: {raw}')
        try:
            value = float(row[v])
            if not math.isfinite(value) or (measures[key]['kind']=='rainfall' and value<0):
                raise ValueError
        except ValueError:
            bad[key] += 1
            continue
        stamp = when.isoformat().replace('+00:00','Z')
        if stamp in data[key] and data[key][stamp]!=value:
            raise ValueError(f'Conflicting observations for {key} at {stamp}')
        data[key][stamp] = value
    if not total:
        raise ValueError('Empty EA archive')
    return dict(day=day.isoformat(),source_rows=total,invalid=bad,readings=data)


def fetch(session,day,measures,folder):
    path = folder/f'{day}.json'
    if path.exists():
        return json.loads(path.read_text())
    for prefix in ('readings-', 'readings-full-'):
        url = f'{BASE}/{prefix}{day}.csv'
        print('Checking',url,flush=True)
        result = download(session,url,day,measures)
        if result is not None:
            break
    else:
        print('Missing both EA archive formats',day)
        return None
    result.update(source=url,retrieved_utc=datetime.now(timezone.utc).isoformat(),
                  purpose='retrospective only')
    tmp = path.with_suffix('.part')
    tmp.write_text(json.dumps(result,allow_nan=False,sort_keys=True))
    tmp.replace(path)
    time.sleep(1)
    return result


def download(session,url,day,measures):
    for attempt in range(3):
        try:
            with session.get(url,stream=True,timeout=(15,120)) as response:
                response.raise_for_status()
                # Requests owns the HTTP stream and handles decompression at EOF.
                lines = response.iter_lines(chunk_size=64*1024)
                return select((line.decode('utf-8') for line in lines),day,measures)
        except requests.HTTPError as exc:
            if exc.response.status_code==404:
                return None
            if exc.response.status_code==429 or exc.response.status_code<500 or attempt==2:
                raise
        except (requests.ConnectionError,requests.Timeout,requests.exceptions.ChunkedEncodingError,
                requests.exceptions.ContentDecodingError):
            if attempt==2:
                raise
        time.sleep(3*(attempt+1))


def coverage(values,period):
    expected = 86400//period
    on_grid = sum(datetime.fromisoformat(t.replace('Z','+00:00')).timestamp()%period==0
                  for t in values)
    return on_grid,len(values)-on_grid,expected-on_grid


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--start',type=date.fromisoformat)
    parser.add_argument('--end',type=date.fromisoformat)
    args = parser.parse_args()
    if args.start is None and args.end is None:
        days = SAMPLE
    elif args.start and args.end and FIRST<=args.start<=args.end<=LAST:
        days = [args.start+timedelta(days=n) for n in range((args.end-args.start).days+1)]
    else:
        parser.error(f'Provide both dates within {FIRST} to {LAST}')
    manifest = (ROOT/'stations.json').read_bytes()
    measures = {s['measure']:s for s in json.loads(manifest)}
    if not measures:
        raise ValueError('Empty gauge manifest')
    folder = ROOT/'archive'/hashlib.sha256(manifest).hexdigest()[:16]
    folder.mkdir(parents=True,exist_ok=True)
    (folder/'stations.json').write_bytes(manifest)
    report = folder/('sample.csv' if args.start is None else f'coverage-{days[0]}-{days[-1]}.csv')
    matched = set()
    with requests.Session() as session, report.open('w',newline='') as output:
        writer = csv.writer(output)
        writer.writerow(['day','kind','measure','label','unit','valid','invalid','nominal_samples','status','on_grid','off_grid','missing_slots'])
        for day in days:
            result = fetch(session,day,measures,folder)
            for key,site in measures.items():
                n = len(result['readings'][key]) if result else None
                bad = result['invalid'][key] if result else None
                status = 'archive missing' if not result else 'observed' if n else 'no valid readings'
                slots = coverage(result['readings'][key],site['period']) if result else (None,)*3
                if n:
                    matched.add(key)
                writer.writerow([day,site['kind'],key,site['label'],site['unit'],n,bad,
                                 86400//site['period'],status,*slots])
                if args.start is None:
                    print(day,site['kind'],site['label'],n,status,'missing slots',slots[2])
            output.flush()
    print(len(matched),'of',len(measures),'gauges observed at least once')
    print(report)


if __name__=='__main__':
    main()
