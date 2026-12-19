"""Refresh London classification and coordinate summaries without changing source fields."""
import sqlite3
from pathlib import Path
import pandas as pd

VIEWS = {
    'lfb_classified': """
        SELECT *, coalesce(IncidentGroup,'Unspecified') AS group_label,
               coalesce(nullif(SpecialServiceType,'NULL'),nullif(StopCodeDescription,'NULL'),
                        'Unspecified') AS detailed_label
        FROM lfb_incidents""",
    'lfb_groups': """
        SELECT group_label, count(*) AS incidents FROM lfb_classified
        GROUP BY 1 ORDER BY 2 DESC""",
    'lfb_types': """
        SELECT group_label, detailed_label, count(*) AS incidents FROM lfb_classified
        GROUP BY 1,2 ORDER BY 1,3 DESC""",
    'lfb_hierarchy': """
        SELECT group_label, StopCodeDescription, SpecialServiceType, count(*) AS incidents
        FROM lfb_classified GROUP BY 1,2,3 ORDER BY 1,4 DESC""",
    'lfb_properties': """
        SELECT PropertyCategory, PropertyType, count(*) AS incidents
        FROM lfb_incidents GROUP BY 1,2 ORDER BY 3 DESC""",
    'lfb_coordinates': """
        SELECT PropertyCategory, geo_status, count(*) AS incidents,
               sum(CASE WHEN cast(Easting_rounded AS REAL) BETWEEN 1 AND 700000
                         AND cast(Northing_rounded AS REAL) BETWEEN 1 AND 1300000
                        THEN 1 ELSE 0 END) AS rounded_grid_in_bounds
        FROM lfb_incidents GROUP BY 1,2 ORDER BY 3 DESC"""
}


def drop_views(db):
    for name in reversed(VIEWS):
        db.execute(f'DROP VIEW IF EXISTS {name}')


def create_views(db):
    for name, query in VIEWS.items():
        db.execute(f'CREATE VIEW {name} AS {query}')


if __name__ == '__main__':
    folder = Path('data/results/profile')
    folder.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect('file:data/hazardwatch.sqlite?mode=rw', uri=True) as db:
        db.execute('BEGIN')
        drop_views(db)
        db.execute("""UPDATE lfb_incidents SET
            Latitude=nullif(Latitude,'NULL'), Longitude=nullif(Longitude,'NULL'),
            IncidentGroup=nullif(IncidentGroup,'NULL'),
            geo_status=CASE WHEN Latitude IS NULL OR Longitude IS NULL
                 OR Latitude='NULL' OR Longitude='NULL' THEN 'incomplete'
                 WHEN Latitude='0' AND Longitude='0' THEN 'zero pair'
                 ELSE geo_status END
            WHERE Latitude='NULL' OR Longitude='NULL' OR IncidentGroup='NULL'
               OR (Latitude='0' AND Longitude='0')""")
        create_views(db)
        for name in list(VIEWS)[1:]:
            frame = pd.read_sql_query('SELECT * FROM ' + name, db)
            print(name, len(frame), frame.incidents.sum())
            frame.to_csv(folder / (name + '.csv'), index=False)
