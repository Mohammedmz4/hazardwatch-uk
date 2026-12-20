"""Read-only Phase 3 aggregation. No incident identifiers or points in the output."""
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT/'data/phase3'
LOCAL = """SELECT IncidentNumber AS id,call_date AS day,call_utc AS utc,
    CAST(HourOfCall AS INTEGER) AS hr,IncGeo_BoroughName AS borough,
    PropertyCategory AS property_category,family,group_label AS grp,
    CAST(Easting_rounded AS INTEGER) AS x,CAST(Northing_rounded AS INTEGER) AS y
    FROM lfb_analysis"""
REMOTE = """SELECT incident_id AS id,call_date AS day,call_utc AS utc,local_hour AS hr,
    borough,property_category,family,incident_group AS grp,
    ST_X(ST_Transform(rounded_location,27700)) AS x,
    ST_Y(ST_Transform(rounded_location,27700)) AS y FROM hw_cloud.incidents"""
METRICS = """count(*) AS incidents,
    sum(case when family='Fire' then 1 else 0 end) AS fires,
    sum(case when family='Flooding' then 1 else 0 end) AS flooding,
    sum(case when family='Hazardous materials' then 1 else 0 end) AS hazmat,
    sum(case when family='Spills and leaks' then 1 else 0 end) AS spills,
    sum(case when family='False Alarm' then 1 else 0 end) AS alarms"""
QUERIES = {
    'quality': """SELECT count(*) AS incidents,count(distinct id) AS ids,
        min(day) AS first_day,max(day) AS last_day,count(distinct day) AS observed_days,
        count(utc) AS timed,count(distinct borough) AS boroughs,
        count(property_category) AS properties,count(weekday.hr) AS hours,
        count(case when x is not null and y is not null then 1 end) AS mapped FROM base weekday""",
    'daily': f'SELECT day,{METRICS} FROM base GROUP BY 1 ORDER BY 1',
    'hourly': 'SELECT day,hr,count(*) AS incidents FROM base GROUP BY 1,2',
    'boroughs': f'SELECT borough,{METRICS} FROM base GROUP BY 1',
    'families': 'SELECT grp,family,count(*) AS incidents FROM base GROUP BY 1,2',
    'properties': """SELECT property_category,family,count(*) AS incidents FROM base GROUP BY 1,2""",
    'labels': '''SELECT cast(x/2000 as integer) AS east,cast(y/2000 as integer) AS north,
        borough,count(*) AS n FROM base GROUP BY 1,2,3 ORDER BY n DESC,borough''',
    'grid': f"""SELECT cast(x/2000 as integer) AS east,cast(y/2000 as integer) AS north,
        {METRICS} FROM base GROUP BY 1,2"""
}

# Complete borough-day denominator. Rain labelled at the end of each preceding hour.
EXPOSURE = """
WITH hourly AS (
 SELECT lat,lon,utc_hour,((utc_hour - interval '1 hour') AT TIME ZONE 'Europe/London')::date AS day,
        rain_mm,temp_c,gust_ms,rh_pct,pressure_hpa,wind_ms FROM hw_cloud.era5
), wx AS (
 SELECT lat,lon,day,sum(rain_mm) AS rain_mm,max(temp_c) AS max_c,max(gust_ms) AS gust_ms,
        avg(rh_pct) AS rh_pct,avg(pressure_hpa) AS pressure_hpa,avg(wind_ms) AS wind_ms,
        count(*) AS hours,max(utc_hour) AS last_hour FROM hourly GROUP BY 1,2,3
), counts AS (
 SELECT borough,call_date AS day,count(*) FILTER (WHERE family='Flooding') AS flooding,
        count(*) FILTER (WHERE family='Fire') AS fires FROM hw_cloud.incidents GROUP BY 1,2
)
SELECT d.borough,d.day,d.n AS incidents,d.population_2021,d.area_km2,
       CASE WHEN d.n IS NOT NULL THEN coalesce(c.flooding,0) END AS flooding,
       CASE WHEN d.n IS NOT NULL THEN coalesce(c.fires,0) END AS fires,
       w.rain_mm,w.max_c,w.gust_ms,w.rh_pct,w.pressure_hpa,w.wind_ms,w.hours,h.holiday,
       w.last_hour = ((d.day+1)::timestamp AT TIME ZONE 'Europe/London') - interval '1 hour'
           AS missing_midnight
FROM hw_cloud.borough_days d JOIN hw_cloud.borough_context b ON b.borough=d.borough
JOIN hw_cloud.calendar h ON h.day=d.day
LEFT JOIN wx w ON w.lat=b.lat AND w.lon=b.lon AND w.day=d.day
LEFT JOIN counts c ON c.borough=d.borough AND c.day=d.day ORDER BY 1,2"""


def read(db,sql):
    cursor = db.execute(sql)
    return pd.DataFrame.from_records(cursor.fetchall(),columns=[c[0] for c in cursor.description])


def validate(tables):
    q = tables['quality'].iloc[0]
    if not q.incidents or q.ids != q.incidents or q.boroughs != 33 or q.mapped != q.incidents:
        raise ValueError('Incident key, coverage or geography check failed')
    for name, frame in tables.items():
        if 'incidents' in frame and frame.incidents.sum()!=q.incidents:
            raise ValueError(f'{name} totals do not reconcile')
    if 'exposure' in tables:
        e = tables['exposure']
        dates = pd.date_range(q.first_day,q.last_day)
        if len(e)!=33*len(dates) or e.duplicated(['borough','day']).any():
            raise ValueError('Borough-day coverage mismatch')
        expected = pd.Series(pd.date_range(dates[0], dates[-1]+pd.Timedelta(days=1),
            tz='Europe/London',freq='h', inclusive='left').date).value_counts()
        if not e.population_2021.fillna(0).gt(0).all():
            raise ValueError('Missing or invalid borough population')
        required = e.day.map(expected)
        # Older UTC imports stop at 23:00 on the final GMT day.
        tail = (e.day.eq(dates[-1].date()) & required.eq(24) & e.hours.eq(23)
                & e['missing_midnight'].eq(True))
        bad = ~e.hours.eq(required).fillna(False) & ~tail.fillna(False)
        if bad.any():
            raise ValueError(f'Incomplete grid hours: {bad.sum()} borough-days from {e.loc[bad, "day"].min()}')
        if tail.any():
            fields = ['rain_mm','max_c','gust_ms','rh_pct','pressure_hpa','wind_ms']
            e.loc[tail,fields] = float('nan')
            print(f'Excluded incomplete weather for {tail.sum()} boroughs on {dates[-1].date()}')
        for key in ('flooding','fires'):
            if e[key].sum()!=tables['daily'][key].sum():
                raise ValueError(f'{key} counts do not reconcile')


def extract(db, remote=False):
    base = REMOTE if remote else LOCAL
    tables = {}
    for k, sql in QUERIES.items():
        if remote and k in ('grid','labels'):
            sql = sql.replace('x/2000','floor(x/2000)').replace('y/2000','floor(y/2000)')
        tables[k] = read(db,'WITH base AS ('+base+') '+sql)
    if remote:
        tables['exposure'] = read(db,EXPOSURE)
        shapes = read(db,'SELECT borough,ST_AsGeoJSON(boundary,5) AS geom FROM hw_cloud.borough_context')
        tables['boundaries'] = shapes
    validate(tables)
    labels = tables.pop('labels').drop_duplicates(['east','north'])
    grid = tables['grid'].merge(labels.drop(columns='n'),on=['east','north'],validate='one_to_one')
    tables['grid'] = grid.loc[grid.incidents>=10].copy()
    for col in ('fires','flooding','hazmat','spills','alarms'):
        tables['grid'][col] = tables['grid'][col].where(tables['grid'][col]>=10)
    DEST.mkdir(parents=True,exist_ok=True)
    for key in ['exposure','boundaries']:
        if key not in tables:
            (DEST/(key+'.csv')).unlink(missing_ok=True)
    for name,frame in tables.items():
        frame.to_csv(DEST/(name+'.csv'),index=False)
    print(tables['quality'].to_string(index=False))


if __name__ == '__main__':
    if os.getenv('NEON_DATABASE_URL'):
        import psycopg
        with psycopg.connect(os.environ['NEON_DATABASE_URL'],sslmode='verify-full',
                sslrootcert='/etc/ssl/certs/ca-certificates.crt',connect_timeout=30) as db:
            db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
            db.execute("SET LOCAL statement_timeout = '150s'")
            extract(db,True)
    else:
        with closing(sqlite3.connect((ROOT/'data/hazardwatch.sqlite').as_uri()+'?mode=ro',uri=True)) as db:
            db.execute('BEGIN')
            extract(db)
