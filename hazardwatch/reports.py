"""Import manually reviewed LFB listing metadata only."""
import csv
import sqlite3
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo


def ingest(db, path):
    with path.open(encoding='utf-8-sig') as file, db:
        db.execute('''CREATE TABLE IF NOT EXISTS lfb_reports(
            url TEXT PRIMARY KEY, listed_local TEXT, borough TEXT, category TEXT)''')
        for row in csv.DictReader(file):
            if not row['url'].startswith('https://www.london-fire.gov.uk/incidents/'):
                raise ValueError(row['url'])
            wall = datetime.strptime(row['listed'], '%d/%m/%Y %I:%M %p')
            local = wall.replace(tzinfo=ZoneInfo('Europe/London'))
            if local.utcoffset() != local.replace(fold=1).utcoffset():
                raise ValueError('Unresolved DST transition')
            db.execute('INSERT OR REPLACE INTO lfb_reports VALUES (?,?,?,?)',
                       (row['url'], local.isoformat(), row['borough'], row['category']))


if __name__ == '__main__':
    Path('data').mkdir(exist_ok=True)
    with sqlite3.connect('data/hazardwatch.sqlite') as connection:
        ingest(connection, Path(sys.argv[1]))
