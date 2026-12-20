"""Read-only borough-day training input for the frozen Phase 4 experiment."""
import json
import os
from pathlib import Path

import pandas as pd

from .forecast import DATA, load_counts

EXPECTED = {'fires':56868, 'flooding':25294, 'hazmat':4244}
SOURCE = DATA/'phase3/cloud-50628585129/map.html'
CURRENT_SQL = """
WITH counts AS (
  SELECT borough, call_date AS day,
         count(*) FILTER (WHERE family='Fire') AS fires,
         count(*) FILTER (WHERE family='Flooding') AS flooding,
         count(*) FILTER (WHERE family='Hazardous materials') AS hazmat
  FROM hw_cloud.incidents
  GROUP BY 1,2
)
SELECT d.day, d.borough, d.population_2021, (h.holiday IS NOT NULL)::int AS holiday,
       CASE WHEN d.n IS NOT NULL THEN coalesce(c.fires,0) END AS fires,
       CASE WHEN d.n IS NOT NULL THEN coalesce(c.flooding,0) END AS flooding,
       CASE WHEN d.n IS NOT NULL THEN coalesce(c.hazmat,0) END AS hazmat
FROM hw_cloud.borough_days d
JOIN hw_cloud.calendar h ON h.day=d.day
LEFT JOIN counts c ON c.day=d.day AND c.borough=d.borough
ORDER BY d.day, d.borough
"""
SQL = f"""SELECT * FROM ({CURRENT_SQL}) frozen
WHERE day BETWEEN DATE '2023-11-01' AND DATE '2026-10-30'
ORDER BY day, borough"""


def population_lookup():
    areas = json.JSONDecoder().raw_decode(SOURCE.read_text().split('const data=')[1])[0]['boroughs']
    return {row['borough']:row['population_2021'] for row in areas}


def local_data():
    days = pd.read_csv(DATA/'phase2/london_days.csv',parse_dates=['day'])
    holiday = days.set_index('day').holiday.notna()
    population = population_lookup()
    frame = pd.DataFrame({key:load_counts(key).loc['2023-11-01':'2026-10-30'].stack(future_stack=True)
                          for key in EXPECTED}).reset_index()
    frame['population_2021'] = frame.borough.map(population)
    frame['holiday'] = frame.day.map(holiday).astype(int)
    return frame


def prepare(frame):
    dates = pd.date_range('2023-11-01','2026-10-30')
    if (len(frame)!=33*len(dates) or frame.borough.nunique()!=33
            or frame.duplicated(['day','borough']).any()
            or not pd.DatetimeIndex(frame.day.unique()).sort_values().equals(dates)
            or frame[['borough','holiday','population_2021']].isna().any().any()
            or not frame.holiday.isin([0,1]).all()
            or not frame.groupby('day').holiday.nunique().eq(1).all()
            or not frame.groupby('borough').population_2021.nunique().eq(1).all()
            or not frame.population_2021.gt(0).all()):
        raise ValueError('Invalid snapshot coverage, holiday or geography')
    matrices = {}
    for key,total in EXPECTED.items():
        values = frame[key]
        if (not values.isna().equals(frame.day.eq('2023-12-31'))
                or values.sum()!=total or values.lt(0).any() or (values.dropna()%1!=0).any()):
            raise ValueError(f'Unexpected snapshot for {key}')
        matrices[key] = frame.pivot(index='day',columns='borough',values=key).sort_index()
    calendar = frame.groupby('day').holiday.first().astype(bool)
    population = frame.groupby('borough').population_2021.first().to_dict()
    return matrices,calendar,population


def export_cloud(path):
    import psycopg
    from .eda import read
    with psycopg.connect(os.environ['NEON_DATABASE_URL'],sslmode='verify-full',
                          sslrootcert='/etc/ssl/certs/ca-certificates.crt',connect_timeout=30) as db:
        db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        db.execute("SET LOCAL statement_timeout = '120s'")
        frame = read(db,SQL)
    frame['day'] = pd.to_datetime(frame.day)
    prepare(frame)
    frame.to_csv(path,index=False)


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('path',type=Path)
    export_cloud(parser.parse_args().path)
