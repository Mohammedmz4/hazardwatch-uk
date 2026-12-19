"""Publish the London analytical subset to a dedicated PostgreSQL project."""
import csv
import io
import os
import sqlite3
from contextlib import closing
from hazardwatch.quality import DB, check

QUERY = """SELECT IncidentNumber,call_date,call_utc,HourOfCall,group_label,
    StopCodeDescription,SpecialServiceType,detailed_label,family,PropertyCategory,
    PropertyType,IncGeo_BoroughName,IncGeo_WardCode,grid_lon,grid_lat
    FROM lfb_analysis"""
LIMIT = 350_000_000


def rows(db):
    for row in db.execute(QUERY):
        lon, lat = row[-2:]
        if lon is None or lat is None or not (-9 <= lon <= 2.1 and 49 <= lat <= 61):
            raise ValueError('Missing or invalid rounded location')
        yield (*row[:-2], round(lon,5), round(lat,5))


def measure(db):
    buf = io.StringIO()
    writer = csv.writer(buf)
    size = 0
    for row in rows(db):
        buf.seek(0)
        buf.truncate()
        writer.writerow(row)
        size += len(buf.getvalue().encode())
    print('Uncompressed analytical CSV bytes',size)


def check_schema(pg):
    access = pg.execute("""SELECT has_schema_privilege(oid,'USAGE'),
        has_schema_privilege(oid,'CREATE') FROM pg_namespace
        WHERE nspname='hw_cloud'""").fetchone()
    if access != (True, True):
        raise PermissionError('Provision hw_cloud and grant USAGE and CREATE to the publisher')


def publish(source,pg,report):
    pg.execute("SET LOCAL lock_timeout = '15s'")
    pg.execute("SELECT pg_advisory_xact_lock(181026)")
    check_schema(pg)
    pg.execute("""CREATE TABLE IF NOT EXISTS hw_cloud.incidents (
        incident_id text PRIMARY KEY, call_date date NOT NULL, call_utc timestamptz,
        local_hour smallint, incident_group text, stop_code text, special_service text,
        label text, family text NOT NULL, property_category text, property_type text,
        borough text, ward_code text, rounded_location geometry(Point,4326) NOT NULL)""")
    previous = pg.execute('SELECT max(call_date) FROM hw_cloud.incidents').fetchone()[0]
    if previous and previous.isoformat() > report['end']:
        raise ValueError('Refusing an older snapshot')
    pg.execute("""CREATE TEMP TABLE stage_cloud (
        id text PRIMARY KEY, day date, utc timestamptz, hr smallint,
        grp text, stop text, service text, label text, family text, category text,
        property text, borough text, ward text, lon double precision, lat double precision)
        ON COMMIT DROP""")
    with pg.cursor() as cursor, cursor.copy('COPY stage_cloud FROM STDIN') as stream:
        for row in rows(source):
            stream.write_row(row)
    pg.execute('TRUNCATE hw_cloud.incidents')
    pg.execute("""INSERT INTO hw_cloud.incidents
        SELECT id,day,utc,hr,grp,stop,service,label,family,category,property,
        borough,ward,ST_SetSRID(ST_MakePoint(lon,lat),4326) FROM stage_cloud""")
    pg.execute('CREATE INDEX IF NOT EXISTS hw_day ON hw_cloud.incidents(call_date)')
    pg.execute('CREATE INDEX IF NOT EXISTS hw_point ON hw_cloud.incidents USING gist(rounded_location)')
    count, size = pg.execute("""SELECT count(*),pg_total_relation_size('hw_cloud.incidents')
        FROM hw_cloud.incidents WHERE ST_IsValid(rounded_location)""").fetchone()
    print('PostGIS rows and bytes including indexes',count,size)
    if count != report['rows'] or size > LIMIT:
        raise ValueError('Cloud export validation failed')


if __name__ == '__main__':
    with closing(sqlite3.connect(DB.resolve().as_uri()+'?mode=ro',uri=True)) as source:
        source.execute('BEGIN')
        report = check(source)
        if os.environ.get('HW_DESTINATION') in ('integration','neon'):
            import psycopg
            opts = {}
            if os.environ['HW_DESTINATION'] == 'neon':
                opts = dict(conninfo=os.environ['NEON_DATABASE_URL'],sslmode='verify-full',
                            sslrootcert='/etc/ssl/certs/ca-certificates.crt')
            with psycopg.connect(connect_timeout=30,**opts) as pg:
                if opts and pg.execute('SELECT pg_database_size(current_database())').fetchone()[0] > 450_000_000:
                    raise ValueError('Insufficient database headroom. Check Neon usage.')
                publish(source,pg,report)
        else:
            measure(source)
