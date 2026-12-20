"""Fetch external dimensions without sending personal or incident records to providers."""
import io
import json
import os
import time
import zipfile
from datetime import timedelta
from pathlib import Path

import pandas as pd
import requests
from hazardwatch.features import population, publish_features
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

ROOT = Path(__file__).resolve().parents[1]
BOROUGHS = ROOT/'reference/boroughs.csv'
CENSUS = 'https://www.nomisweb.co.uk/output/census/2021/census2021-ts006.zip'
BOUNDARIES = ('https://services1.arcgis.com/ESMARspQHYMw9BZ9/arcgis/rest/services/'
              'Local_Authority_Districts_May_2024_Boundaries_UK_BGC/FeatureServer/0/query')
HOLIDAYS = 'https://www.gov.uk/bank-holidays.json'
WEATHER = 'https://archive-api.open-meteo.com/v1/archive'
FIELDS = ['temperature_2m','relative_humidity_2m','rain','wind_speed_10m','pressure_msl','wind_gusts_10m']
HTTP = requests.Session()
HTTP.mount('https://',HTTPAdapter(max_retries=Retry(total=3,backoff_factor=3,
    status_forcelist=[429,500,502,503,504],respect_retry_after_header=True)))


def fetch(url, **params):
    response = HTTP.get(url,params=params,timeout=(15,120))
    response.raise_for_status()
    return response


def density(blob, codes):
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        for path in sorted(archive.namelist(),key=lambda p: 'ltla' not in p.lower()):
            if not path.lower().endswith('.csv') or 'ltla' not in path.lower():
                continue
            with archive.open(path) as stream:
                frame = pd.read_csv(stream,encoding='utf-8-sig')
            key = next(c for c in frame if frame[c].isin(codes).any())
            columns = [c for c in frame if any(w in c.lower() for w in ('density','square kilometre','sq km'))]
            if not columns and len(frame.columns)==4:
                columns = [frame.columns[-1]]
            if len(columns)!=1:
                raise ValueError(f'Check TS006 headers: {frame.columns.tolist()}')
            values = pd.to_numeric(frame.set_index(key)[columns[0]].reindex(codes))
            if values.gt(0).all():
                return values.to_dict()
    raise ValueError('TS006 did not supply all 33 London densities')


def geography():
    from shapely.geometry import shape
    boroughs = pd.read_csv(BOROUGHS)
    codes = set(boroughs.code)
    densities = density(fetch(CENSUS).content,sorted(codes))
    geo = fetch(BOUNDARIES,where="LAD24CD LIKE 'E090%'",outFields='LAD24CD,LAD24NM',
                returnGeometry='true',outSR=4326,f='geojson').json()
    result = []
    for feature in geo['features']:
        code = feature['properties']['LAD24CD']
        polygon = shape(feature['geometry'])
        if not polygon.is_valid or polygon.is_empty or polygon.geom_type not in ('Polygon','MultiPolygon'):
            raise ValueError(f'Invalid boundary {code}')
        pt = polygon.representative_point()
        point = (round(pt.y*4)/4,round(pt.x*4)/4)
        result.append((code,densities[code],*point,json.dumps(feature['geometry'])))
    if len(result)!=33 or {r[0] for r in result}!=codes:
        raise ValueError('Incomplete or duplicated boundary codes')
    return boroughs.merge(pd.DataFrame(result,columns=['code','density','lat','lon','geometry']),
                          on='code',validate='one_to_one')


def calendar(start,end,events):
    holidays = {x['date']:x['title'] for x in events}
    days = pd.date_range(start,end)
    for year in days.year.unique():
        if sum(d.startswith(str(year)) for d in holidays)<8:
            raise ValueError(f'Incomplete England and Wales holiday calendar for {year}')
    return [(d.date(),d.isoweekday(),holidays.get(d.date().isoformat())) for d in days]


def hourly(lat,lon,start,end):
    # Fetch UTC, including four days of history for BST and prior 72-hour windows.
    first = start-timedelta(days=4)
    for year in range(first.year,end.year+1):
        a = max(first,first.replace(year=year,month=1,day=1))
        b = min(end,end.replace(year=year,month=12,day=31))
        payload = fetch(WEATHER,latitude=lat,longitude=lon,start_date=a.isoformat(),
                        end_date=b.isoformat(),hourly=','.join(FIELDS),models='era5',
                        timezone='GMT',wind_speed_unit='ms',cell_selection='nearest',elevation='nan').json()
        data = pd.DataFrame(payload['hourly'])
        stamps = pd.DatetimeIndex(pd.to_datetime(data.time,utc=True))
        expected = pd.date_range(a,b+timedelta(days=1),inclusive='left',freq='h',tz='UTC')
        if not stamps.equals(expected) or data[FIELDS].isna().any().any():
            raise ValueError(f'Incomplete ERA5 cell {lat}, {lon} in {year}')
        if not data.relative_humidity_2m.between(0,100).all() or (data[['rain','wind_speed_10m','wind_gusts_10m']]<0).any().any():
            raise ValueError('Invalid physical units')
        if abs(payload['latitude']-lat)>.13 or abs(payload['longitude']-lon)>.13:
            raise ValueError('Unexpected ERA5 grid location')
        print('ERA5',lat,lon,year,len(data),flush=True)
        yield from ((lat,lon,t.to_pydatetime(),*v) for t,v in
                    zip(stamps,data[FIELDS].itertuples(index=False,name=None)))
        time.sleep(7)


def publish(db,geo,days,weather,bounds,populations):
    with db.transaction():
        db.execute('SET LOCAL lock_timeout = \'15s\'')
        db.execute('SELECT pg_advisory_xact_lock(181026)')
        if db.execute('SELECT min(call_date),max(call_date),count(*) FROM hw_cloud.incidents').fetchone()!=bounds:
            raise ValueError('Snapshot changed during download')
        db.execute("""CREATE TABLE IF NOT EXISTS hw_cloud.borough_context(
            code text PRIMARY KEY,borough text UNIQUE,density_2021 real,lat real,lon real,
            boundary geometry(Geometry,4326))""")
        db.execute("""CREATE TABLE IF NOT EXISTS hw_cloud.calendar(
            day date PRIMARY KEY,iso_weekday integer,holiday text)""")
        db.execute("""CREATE TABLE IF NOT EXISTS hw_cloud.era5(
            lat real,lon real,utc_hour timestamptz,temp_c real,rh_pct real,rain_mm real,
            wind_ms real,pressure_hpa real,gust_ms real,PRIMARY KEY(lat,lon,utc_hour))""")
        db.execute('TRUNCATE hw_cloud.calendar,hw_cloud.era5,hw_cloud.borough_context')
        with db.cursor() as cur:
            cur.executemany("""INSERT INTO hw_cloud.borough_context VALUES
                (%s,%s,%s,%s,%s,ST_SetSRID(ST_GeomFromGeoJSON(%s::text),4326))""",
                geo.itertuples(index=False,name=None))
            for table,records in [('calendar',days),('era5',weather)]:
                with cur.copy(f'COPY hw_cloud.{table} FROM STDIN') as stream:
                    for record in records:
                        stream.write_row(record)
        db.execute("""CREATE OR REPLACE VIEW hw_cloud.enriched AS
            SELECT i.*,b.code,b.density_2021,c.iso_weekday,c.holiday,
                w.utc_hour,w.temp_c,w.rh_pct,w.rain_mm,w.wind_ms,w.pressure_hpa,w.gust_ms
            FROM hw_cloud.incidents i
            LEFT JOIN hw_cloud.borough_context b ON b.borough=i.borough
            LEFT JOIN hw_cloud.calendar c ON c.day=i.call_date
            LEFT JOIN hw_cloud.era5 w ON w.lat=b.lat AND w.lon=b.lon
              AND w.utc_hour=date_trunc('hour',i.call_utc,'UTC')""")
        counts = db.execute("""SELECT count(*),count(code),count(iso_weekday),count(call_utc),count(utc_hour)
            FROM hw_cloud.enriched""").fetchone()
        if counts[:3]!=(bounds[2],)*3 or counts[3]!=counts[4]:
            raise ValueError(f'Join coverage failed {counts}')
        totals = publish_features(db,geo,days,weather,populations)
        print('Rows, distinct IDs, population, area, timed, prior weather, invalid rain, prior counts',totals)
        print('Rows, boroughs matched, calendar matched, timed, weather matched',counts)


if __name__=='__main__':
    import psycopg
    with psycopg.connect(os.environ['NEON_DATABASE_URL'],sslmode='verify-full',
                         sslrootcert='/etc/ssl/certs/ca-certificates.crt',autocommit=True) as db:
        bounds=db.execute('SELECT min(call_date),max(call_date),count(*) FROM hw_cloud.incidents').fetchone()
        if not bounds[2] or db.execute('SELECT pg_database_size(current_database())').fetchone()[0]>450_000_000:
            raise ValueError('Check incident table and storage')
    start,end,_ = bounds
    days=calendar(start,end,fetch(HOLIDAYS).json()['england-and-wales']['events'])
    geo=geography()
    populations=population(fetch(CENSUS.replace("ts006","ts001")).content,sorted(geo.code))
    records=[]
    for lat,lon in sorted(set(zip(geo.lat,geo.lon))):
        # The last rain interval ends at the following local midnight.
        closing_day = (pd.Timestamp(end + timedelta(days=1), tz='Europe/London')
                       .tz_convert('UTC').date())
        records.extend(hourly(lat,lon,start,closing_day))
    with psycopg.connect(os.environ['NEON_DATABASE_URL'],sslmode='verify-full',
                         sslrootcert='/etc/ssl/certs/ca-certificates.crt',autocommit=True) as db:
        publish(db,geo,days,records,bounds,populations)
