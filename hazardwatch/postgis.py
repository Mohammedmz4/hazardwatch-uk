"""Publish a validated SQLite snapshot in a single PostgreSQL transaction."""
import json
import os
import sqlite3
from hazardwatch.quality import check, DB


def load(source, target):
    report = check(source)
    target.execute("SELECT pg_advisory_xact_lock(181023)")
    target.execute("""CREATE TABLE IF NOT EXISTS hw.incidents (
        incident_id text PRIMARY KEY, call_date date NOT NULL, call_utc timestamptz,
        family text NOT NULL, borough text, location_source text NOT NULL,
        location geometry(Point,4326) NOT NULL, attributes jsonb NOT NULL)""")
    target.execute("""CREATE TABLE IF NOT EXISTS hw.refreshes (
        finished_at timestamptz DEFAULT clock_timestamp(), quality jsonb NOT NULL)""")
    previous = target.execute("SELECT max(call_date) FROM hw.incidents").fetchone()[0]
    if previous and report['end'] < previous.isoformat():
        raise ValueError('Refusing to replace newer data')
    target.execute("""CREATE TEMP TABLE incoming (
        id text PRIMARY KEY, day date, utc timestamptz, family text, borough text,
        origin text, lon double precision, lat double precision, attributes jsonb)
        ON COMMIT DROP""")
    source.row_factory = sqlite3.Row
    with target.cursor() as cursor, cursor.copy('COPY incoming FROM STDIN') as stream:
        for row in source.execute('SELECT * FROM lfb_analysis'):
            stream.write_row((row['IncidentNumber'],row['call_date'],row['call_utc'],
                              row['family'],row['IncGeo_BoroughName'],row['location_source'],
                              row['map_lon'],row['map_lat'],json.dumps(dict(row),allow_nan=False)))
    target.execute('DELETE FROM hw.incidents')
    inserted = target.execute("""INSERT INTO hw.incidents
        SELECT id, day, utc, family, borough, origin, ST_SetSRID(ST_MakePoint(lon,lat),4326),
        attributes FROM incoming""").rowcount
    if inserted != report['rows']:
        raise ValueError('PostGIS row count mismatch')
    target.execute('CREATE INDEX IF NOT EXISTS incidents_location ON hw.incidents USING gist(location)')
    target.execute('CREATE INDEX IF NOT EXISTS incidents_date ON hw.incidents(call_date)')
    target.execute('INSERT INTO hw.refreshes(quality) VALUES (%s)',(json.dumps(report),))
    print('PostGIS rows',inserted)


if __name__ == '__main__':
    import psycopg
    with sqlite3.connect(DB.resolve().as_uri()+'?mode=ro',uri=True) as source:
        source.execute('BEGIN')
        with psycopg.connect(os.environ.get('DATABASE_URL',''),connect_timeout=15) as target:
            load(source,target)
