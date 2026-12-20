"""London Fire Brigade historical snapshot loader."""
import argparse
import hashlib
import json
import sqlite3
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import pandas as pd
from hazardwatch.profile import create_views, drop_views
import requests

API = 'https://data.london.gov.uk/api/v3/dataset/em8xy'
ZONE = 'Europe/London'
FIELDS = ['IncidentGroup', 'StopCodeDescription', 'SpecialServiceType']
RULES = {
    'gas_leak': r'\bgas (?:leak|escape|release)|escape of gas',
    'hazardous_materials': r'haz\s*mat|hazardous (?:material|substance)',
    'chemical': r'\bchemical|\bacid spill',
    'carbon_monoxide': r'carbon monoxide|\bCO (?:alarm|leak|poisoning)',
    'environmental': r'environment|pollution|oil spill|flooding',
}


def incident_resource(item):
    title = item['title'].lower()
    return 'incident' in title and '2009' not in title and 'metadata' not in title


def download():
    folder = Path('data/raw')
    folder.mkdir(parents=True, exist_ok=True)
    response = requests.get(API, timeout=45)
    response.raise_for_status()
    catalogue = response.json()
    (folder / 'catalogue.json').write_text(json.dumps(catalogue, indent=2))
    files = []
    for key, item in catalogue['resources'].items():
        title = item['title'].lower()
        url = urljoin(API, item['url'])
        if not incident_resource(item):
            continue
        suffix = Path(urlsplit(url).path).suffix.lower()
        if suffix not in ('.xlsx', '.csv'):
            suffix = '.csv' if '.csv' in title else '.xlsx'
        path = folder / (Path(key).name + suffix)
        tmp = path.with_suffix('.part')
        print(title, url, flush=True)
        with requests.get(url, stream=True, timeout=120) as source:
            source.raise_for_status()
            with tmp.open('wb') as output:
                for block in source.iter_content(1024**2):
                    output.write(block)
        tmp.replace(path)
        files.append(path)
    if not files:
        raise ValueError('No matching resources. Inspect data/raw/catalogue.json')
    return files


def read(path):
    if path.suffix.lower() == '.csv':
        try:
            df = pd.read_csv(path, dtype=str, keep_default_na=False)
        except UnicodeDecodeError:
            df = pd.read_csv(path, dtype=str, keep_default_na=False, encoding='cp1252')
    else:
        df = pd.read_excel(path, dtype=str, keep_default_na=False)
    df.columns = df.columns.str.strip()
    df['source_file'] = path.name
    return df


def localise(wall):
    return wall.dt.tz_localize(ZONE, ambiguous='NaT', nonexistent='NaT')


def clean(df):
    df = df.astype('string').apply(lambda s: s.str.strip()).replace(['', 'NULL'], pd.NA)
    df = df.dropna(how='all', subset=df.columns.difference(['source_file']))
    day = df.DateOfCall.str.split(' ').str[0]
    dates = pd.to_datetime(day, format='mixed', dayfirst=True, errors='coerce')
    iso = day.str.match(r'^\d{4}-')
    dates.loc[iso.fillna(False)] = pd.to_datetime(day[iso.fillna(False)], errors='coerce')
    df['call_date'] = dates.dt.strftime('%Y-%m-%d')
    clock = df.TimeOfCall.str.replace(r'^(\d{1,2}:\d\d)$', r'\1:00', regex=True)
    fraction = pd.to_numeric(clock, errors='coerce')
    numeric = fraction.between(0, 1, inclusive='left').fillna(False)
    if numeric.any():
        seconds = (fraction[numeric] * 86400).round().astype(int)
        clock.loc[numeric] = pd.to_datetime(seconds, unit='s').dt.strftime('%H:%M:%S')
    wall = pd.to_datetime(df.call_date + ' ' + clock, format='%Y-%m-%d %H:%M:%S', errors='coerce')
    local = localise(wall)
    df['call_local'] = local.map(lambda t: t.isoformat() if pd.notna(t) else None)
    df['call_utc'] = local.dt.tz_convert('UTC').dt.strftime('%Y-%m-%dT%H:%M:%SZ')
    df['time_status'] = 'valid'
    df.loc[local.isna(), 'time_status'] = 'DST unresolved'
    df.loc[wall.isna(), 'time_status'] = 'missing or invalid'
    lat, lon = [pd.to_numeric(df[c], errors='coerce') for c in ['Latitude', 'Longitude']]
    valid = (lat.between(49, 61) & lon.between(-9, 2.1)).fillna(False)
    df['geo_status'] = 'invalid or outside UK bounds'
    df.loc[df.Latitude.isna() | df.Longitude.isna(), 'geo_status'] = 'incomplete'
    df.loc[lat.eq(0) & lon.eq(0), 'geo_status'] = 'zero pair'
    df.loc[valid, 'geo_status'] = 'within UK bounds'
    df['valid_lat'], df['valid_lon'] = lat.where(valid), lon.where(valid)
    df['fire'] = df.IncidentGroup.str.lower().eq('fire').fillna(False).astype(int)
    labels = df[FIELDS].fillna('')
    for name, pattern in RULES.items():
        df[name] = labels.apply(lambda s: s.str.contains(pattern, case=False)).any(axis=1).astype(int)
    return df


def publish(df, db, months=36):
    dates = pd.to_datetime(df.call_date)
    end = dates.max()
    start = end.to_period('M').to_timestamp() - pd.DateOffset(months=months-1)
    window = df.loc[dates >= start].copy()
    missing = pd.period_range(start, end, freq='M').difference(dates.dt.to_period('M'))
    if len(missing):
        raise ValueError(f'Missing months {missing}. Supply additional LFB files.')
    rejected = df.loc[dates.isna() | ((dates >= start) & df.IncidentNumber.isna())]
    window = window.dropna(subset=['IncidentNumber'])
    rows = window.drop_duplicates('IncidentNumber', keep='last')
    duplicates = window[window.duplicated('IncidentNumber', keep=False)]
    for name, frame in [('incidents', rows), ('rejected', rejected), ('duplicates', duplicates)]:
        frame.to_sql('stage_' + name, db, if_exists='replace', index=False, chunksize=5000)
    with db:
        db.execute('BEGIN')
        db.execute('DROP VIEW IF EXISTS lfb_analysis')
        db.execute('DROP TABLE IF EXISTS lfb_features')
        drop_views(db)
        for name in ('incidents', 'rejected', 'duplicates'):
            db.execute(f'DROP TABLE IF EXISTS lfb_{name}')
            db.execute(f'ALTER TABLE stage_{name} RENAME TO lfb_{name}')
        db.execute('CREATE UNIQUE INDEX lfb_id ON lfb_incidents(IncidentNumber)')
        db.execute('CREATE INDEX lfb_date ON lfb_incidents(call_date)')
        create_views(db)
    print(start.date(), end.date(), 'incidents', len(rows), 'removed', len(window)-len(rows),
          'rejected', len(rejected))
    print(rows[['fire', *RULES]].sum())


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('files', nargs='*', type=Path)
    args = parser.parse_args()
    files = args.files or download()
    Path('data').mkdir(exist_ok=True)
    for path in files:
        with path.open('rb') as stream:
            print(path, hashlib.file_digest(stream, 'sha256').hexdigest())
    data = pd.concat([read(path) for path in files], ignore_index=True)
    with sqlite3.connect('data/hazardwatch.sqlite') as db:
        publish(clean(data), db)
