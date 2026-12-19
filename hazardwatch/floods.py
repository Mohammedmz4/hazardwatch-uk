"""One Environment Agency snapshot per invocation, isolated from LFB attendance data."""
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import requests

URL = 'https://environment.data.gov.uk/flood-monitoring/id/floods'
PARAMS = {'lat':51.5074, 'long':-0.1278, 'dist':35, '_limit':500}


def save(db, payload, fetched):
    items = payload['items']
    if not isinstance(items,list) or len(items)>=PARAMS['_limit'] or payload.get('meta',{}).get('next'):
        raise ValueError('Incomplete or invalid snapshot')
    rows = []
    for item in items:
        if not item['floodAreaID'] or item['severityLevel'] not in (1,2,3,4):
            raise ValueError('Invalid warning')
        rows.append((item['floodAreaID'],item['severityLevel'],item['timeRaised'],json.dumps(item)))
    with db:
        db.execute('BEGIN')
        db.execute('CREATE TABLE IF NOT EXISTS ea_warnings(area TEXT PRIMARY KEY,level INTEGER,raised TEXT,payload TEXT)')
        db.execute('CREATE TABLE IF NOT EXISTS ea_sync(id INTEGER PRIMARY KEY,fetched_utc TEXT,source TEXT)')
        db.execute('DELETE FROM ea_warnings')
        db.executemany('INSERT INTO ea_warnings VALUES(?,?,?,?)',rows)
        db.execute('INSERT OR REPLACE INTO ea_sync VALUES(1,?,?)',(fetched,requests.Request('GET',URL,params=PARAMS).prepare().url))
        db.execute("""CREATE VIEW IF NOT EXISTS ea_active AS SELECT w.*,s.fetched_utc
                    FROM ea_warnings w CROSS JOIN ea_sync s WHERE level BETWEEN 1 AND 3
                    AND julianday(s.fetched_utc)>=julianday('now','-30 minutes')""")
    print(fetched, len(rows), 'area records including withdrawn warnings')


if __name__ == '__main__':
    Path('data').mkdir(exist_ok=True)
    response = requests.get(URL,params=PARAMS,timeout=30,headers={'Accept':'application/json'})
    response.raise_for_status()
    with sqlite3.connect('data/floods.sqlite') as conn:
        save(conn,response.json(),datetime.now(timezone.utc).isoformat())
