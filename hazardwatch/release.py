"""Compare the London catalogue with the published incident and enrichment months."""
from datetime import date
import os

import requests

from .etl import API, incident_resource


def latest_month(catalogue):
    months = []
    for item in catalogue['resources'].values():
        if incident_resource(item):
            month = (item.get('timeframe') or {}).get('to')
            if not isinstance(month, str) or len(month) != 7:
                raise ValueError('Missing LFB release month')
            months.append(date.fromisoformat(month+'-01'))
    if not months:
        raise ValueError('No London incident files in catalogue')
    return max(months)


def decision(month, incidents, context):
    if incidents is None:
        raise ValueError('Initial publication requires Phase 1 setup')
    published = incidents.replace(day=1)
    if month < published:
        raise ValueError('Catalogue older than published incidents')
    if month > published:
        return 'refresh'
    if context != incidents:
        return 'enrich'
    return 'current'


def main():
    import psycopg
    response = requests.get(API, timeout=45)
    response.raise_for_status()
    month = latest_month(response.json())
    with psycopg.connect(os.environ['NEON_DATABASE_URL'], sslmode='verify-full',
                         sslrootcert='/etc/ssl/certs/ca-certificates.crt',connect_timeout=30) as db:
        db.execute('SET TRANSACTION READ ONLY')
        db.execute("SET LOCAL statement_timeout = '30s'")
        incidents, context = db.execute("""
            SELECT (SELECT max(call_date) FROM hw_cloud.incidents),
                   (SELECT max(day) FROM hw_cloud.borough_days)
        """).fetchone()
    action = decision(month, incidents, context)
    print('London catalogue',month.strftime('%Y-%m'),'incidents',incidents,'context',context,action)
    if 'GITHUB_OUTPUT' in os.environ:
        with open(os.environ['GITHUB_OUTPUT'],'a') as out:
            print('action='+action,file=out)


if __name__ == '__main__':
    main()
