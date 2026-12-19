"""Fail closed before delivering a London analytical snapshot."""
from datetime import date, datetime
import json
from datetime import timedelta
import calendar
from pathlib import Path
import sqlite3
from zoneinfo import ZoneInfo

DB = Path('data/hazardwatch.sqlite')


def check(db, months=36):
    if db.execute('PRAGMA quick_check').fetchall() != [('ok',)]:
        raise ValueError('SQLite integrity check failed')
    values = db.execute("""SELECT count(*),count(DISTINCT IncidentNumber),
        min(call_date),max(call_date),count(DISTINCT substr(call_date,1,7)),
        count(DISTINCT call_date),
        sum(CASE WHEN map_lat BETWEEN 49 AND 61 AND map_lon BETWEEN -9 AND 2.1
            THEN 1 ELSE 0 END),
        sum(location_source='rounded grid'),sum(family='Review'),
        sum(call_utc IS NULL),sum(call_date IS NULL OR date(call_date) IS NULL)
        FROM lfb_analysis""").fetchone()
    rows, ids, start, end, periods, days, mapped, rounded, review, unresolved, invalid = values
    source = db.execute('SELECT count(*) FROM lfb_incidents').fetchone()[0]
    rejected = db.execute('SELECT count(*) FROM lfb_rejected').fetchone()[0]
    if not rows or rows != ids or rows != source or rows != mapped or review or invalid or rejected:
        raise ValueError(f'Invalid coverage, classifications or rejects: {values}, {source=}, {rejected=}')
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    observed = {row[0] for row in db.execute('SELECT DISTINCT call_date FROM lfb_incidents')}
    gaps = sorted({(first+timedelta(days=i)).isoformat() for i in range((last-first).days+1)} - observed)
    if set(gaps) - {'2023-12-31'}:
        raise ValueError(f'Unexpected calendar gaps: {gaps[:10]}')
    if periods != months or first.day != 1:
        raise ValueError('Unexpected time window or missing calendar days')
    if last > datetime.now(ZoneInfo('Europe/London')).date():
        raise ValueError('Future attendance date')
    return dict(rows=rows, start=start, end=end, months=periods, days=days, mapped=mapped,
                missing_dates=gaps, partial_final_month=last.day != calendar.monthrange(last.year,last.month)[1],
                rounded=rounded, unresolved_times=unresolved, rejected=rejected)


if __name__ == '__main__':
    with sqlite3.connect(DB.resolve().as_uri()+'?mode=ro',uri=True) as db:
        result = json.dumps(check(db),indent=2)
        print(result)
        folder = Path('data/results/analysis')
        folder.mkdir(parents=True,exist_ok=True)
        (folder/'quality.json').write_text(result+'\n')
