"""Health checks and restricted application-schema backups for Airflow."""
from datetime import datetime, timezone, timedelta
import os
from pathlib import Path
import shutil
from contextlib import closing
import sqlite3
import subprocess
import sys

BACKUPS = Path('data/backups')


def fresh(path=Path('data/floods.sqlite')):
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as db:
        row = db.execute('SELECT fetched_utc FROM ea_sync WHERE id=1').fetchone()
        if not row or not timedelta(0) <= datetime.now(timezone.utc)-datetime.fromisoformat(row[0]) <= timedelta(minutes=30):
            raise ValueError('Missing or stale Environment Agency sync')
        print('Fresh snapshot',row[0], 'active areas',db.execute('SELECT count(*) FROM ea_active').fetchone()[0])


def database():
    import psycopg
    with psycopg.connect(connect_timeout=15) as conn:
        row = conn.execute("""SELECT quality->>'rows',quality->>'end',finished_at
            FROM hw.refreshes ORDER BY finished_at DESC LIMIT 1""").fetchone()
        counts = conn.execute("""SELECT count(*),max(call_date),count(DISTINCT incident_id),
            count(*) FILTER (WHERE ST_IsValid(location) AND ST_SRID(location)=4326)
            FROM hw.incidents""").fetchone()
        if not row or not counts[0] or counts != (int(row[0]),counts[1],int(row[0]),int(row[0])) or str(counts[1]) != row[1]:
            raise ValueError('PostGIS snapshot and refresh audit disagree')
        now = datetime.now(timezone.utc)
        if now-row[2] > timedelta(days=40) or (now.date()-counts[1]).days > 100:
            raise ValueError('Historical refresh or latest source date is stale')
        print('Verified incidents',counts[0],'through',counts[1])


def space():
    free = shutil.disk_usage('data').free
    print('Available bytes',free)
    if free < 2*1024**3:
        raise ValueError('Less than 2 GiB available for backups')


def inspect_archive(path):
    subprocess.run(['pg_restore','--list',str(path)],check=True,stdout=subprocess.DEVNULL)
    subprocess.run(['pg_restore','--file=/dev/null',str(path)],check=True)


def dump():
    BACKUPS.mkdir(mode=0o700,parents=True,exist_ok=True)
    destination = BACKUPS / datetime.now(timezone.utc).strftime('hw-%Y%m%dT%H%M%SZ.dump')
    temp = destination.with_suffix('.part')
    try:
        with temp.open('xb') as stream:
            subprocess.run(['pg_dump','-Fc','--schema=hw','--no-password'],stdout=stream,check=True)
        inspect_archive(temp)
        os.replace(temp,destination)
        print(destination)
    finally:
        temp.unlink(missing_ok=True)


def verify():
    latest = max(BACKUPS.glob('hw-*.dump'))
    if datetime.now(timezone.utc).timestamp()-latest.stat().st_mtime > 3600:
        raise ValueError('No recent backup')
    inspect_archive(latest)
    print('Readable archive', latest, latest.stat().st_size)


if __name__ == '__main__':
    os.umask(0o077)
    {'fresh':fresh,'database':database,'space':space,'dump':dump,'verify':verify}[sys.argv[1]]()
