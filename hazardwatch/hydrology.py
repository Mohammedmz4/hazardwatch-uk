"""Check historic EA Hydrology candidates without merging them into live gauges."""
import json
import math
from pathlib import Path
import time
from urllib.parse import urlsplit

import requests

from .gauge_archive import ROOT, SAMPLE

API = 'https://environment.data.gov.uk/hydrology'
PROPERTIES = dict(flow='waterFlow',level='waterLevel',groundwater='groundwaterLevel',
                  rainfall='rainfall')


def identifier(item):
    uri = item.get('@id','') if isinstance(item,dict) else item
    return urlsplit(uri).path.rstrip('/').split('/')[-1]


def get(session,endpoint,**params):
    time.sleep(0.5)
    response = session.get(f'{API}/{endpoint}.json',params=dict(params,_limit=1000),timeout=(12,60))
    response.raise_for_status()
    items = response.json()['items']
    if not isinstance(items,list) or len(items)>=1000:
        raise ValueError('Invalid or possibly truncated response')
    return items


def candidates(site,stations,measures):
    matched = []
    for station in stations:
        if station.get('stationReference')!=site['station']:
            continue
        guid = identifier(station)
        if not guid:
            continue
        for row in measures(guid,PROPERTIES[site['kind']]):
            if row.get('unitName')!=site['unit'] or not identifier(row):
                continue
            if row.get('period') and float(row['period'])!=site['period']:
                continue
            if site['kind']=='level' and row.get('qualifier','').lower()!='stage':
                continue
            matched.append(row)
    return matched


def sample(session,measure,day):
    rows = get(session,'data/readings',measure=measure,date=day.isoformat())
    for row in rows:
        if identifier(row.get('measure',''))!=measure or row.get('date',str(row.get('dateTime'))[:10])!=day.isoformat():
            raise ValueError('Unexpected measure or day')
    return rows


def main():
    sites = json.loads((ROOT/'stations.json').read_text())
    folder = ROOT/'hydrology'
    folder.mkdir(parents=True,exist_ok=True)
    found = {day:set() for day in SAMPLE}
    failures = 0
    with requests.Session() as session:
        stations = {}
        def measures(guid,prop):
            return get(session,'id/measures',station=guid,observedProperty=prop)
        for site in sites:
            key = site['station']
            print(key,site['kind'],flush=True)
            try:
                if key not in stations:
                    stations[key] = get(session,'id/stations',lat=site['lat'],long=site['lon'],dist=2)
                options = candidates(site,stations[key],measures)
                if not options:
                    print('  No matching series. Nearby stations are excluded.')
                for option in options:
                    measure = identifier(option)
                    if not all(c.isalnum() or c in '._-' for c in measure):
                        raise ValueError('Unexpected measure identifier')
                    counts = []
                    for day in SAMPLE:
                        path = folder/f'{measure}-{day}.json'
                        if path.exists():
                            rows = json.loads(path.read_text())['items']
                        else:
                            rows = sample(session,measure,day)
                            if rows:
                                tmp = path.with_suffix('.part')
                                tmp.write_text(json.dumps(dict(source=API,metadata=option,items=rows,
                                                         purpose='retrospective candidate only')))
                                tmp.replace(path)
                        n = len({r['dateTime'] for r in rows if r.get('dateTime') and
                                 isinstance(r.get('value'),(int,float)) and math.isfinite(r['value'])})
                        counts.append(n)
                        if n:
                            found[day].add(site['measure'])
                    print(' ',measure,*counts,flush=True)
            except (requests.RequestException,KeyError,ValueError) as exc:
                print('  Check failed',exc)
                failures += 1
                if getattr(getattr(exc,'response',None),'status_code',None)==429:
                    raise SystemExit('Rate limited. Retry later.')
    for day,keys in found.items():
        print(day,len(keys),'of',len(sites),'gauges with candidate readings')
    print('Separate research samples in',folder)
    if failures:
        raise SystemExit(f'{failures} gauge checks incomplete')


if __name__=='__main__':
    main()
