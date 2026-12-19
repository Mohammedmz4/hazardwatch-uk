"""Rebuild local incident features and publish aggregate tables only."""
import sqlite3
from pathlib import Path
import numpy as np
import pandas as pd
from hazardwatch.grid import convert

GROUPS = {
    'Hazardous materials': ['Hazardous Materials incident'],
    'Spills and leaks': ['Spills and Leaks (not RTC)'],
    'Flooding': ['Flooding'],
    'Transport': ['RTC','Other Transport incident'],
    'Public safety and access': ['Lift Release','Making Safe (not RTC)','Effecting entry/exit','Alleged Fire Risk'],
    'Medical and welfare': ['Medical Incident','Suicide/attempts'],
    'Rescue': ['Other rescue/release of persons','Rescue or evacuation from water','Removal of objects from people'],
    'Evacuation': ['Evacuation (no fire)'],
    'Animal assistance': ['Animal assistance incidents'],
    'Operational support': ['Advice Only','No action (not false alarm)','Assist other agencies',
                            'Stand By','Water provision','Use of Special Operations Room'],
}
LOOKUP = {label: family for family, labels in GROUPS.items() for label in labels}


def classify(df):
    family = df.detailed_label.map(LOOKUP).fillna('Review')
    return family.where(df.group_label.eq('Special Service'), df.group_label)


def build(db, folder):
    folder.mkdir(parents=True, exist_ok=True)
    df = pd.read_sql_query("""SELECT IncidentNumber, group_label,detailed_label,
        PropertyCategory,PropertyType,IncGeo_BoroughName,call_date,HourOfCall,
        valid_lat,valid_lon,Easting_rounded,Northing_rounded FROM lfb_classified""", db)
    df['family'] = classify(df)
    e,n = [pd.to_numeric(df[c],errors='coerce') for c in ['Easting_rounded','Northing_rounded']]
    lat,lon = convert(e,n)
    ok = e.between(1,700000)&n.between(1,1300000)&(lat>=49)&(lat<=61)&(lon>=-9)&(lon<=2.1)
    df['grid_lat'],df['grid_lon'] = np.where(ok,lat,np.nan),np.where(ok,lon,np.nan)
    df['map_lat'] = df.valid_lat.fillna(df.grid_lat)
    df['map_lon'] = df.valid_lon.fillna(df.grid_lon)
    df['location_source'] = np.select([df.valid_lat.notna(),ok],['published','rounded grid'],'missing')
    df['month'] = df.call_date.str[:7]
    df['hour'] = pd.to_numeric(df.HourOfCall,errors='coerce')
    delta = np.hypot((df.valid_lat-lat)*111320,(df.valid_lon-lon)*111320*np.cos(np.radians(lat)))
    print('Grid comparison in metres',delta.describe(percentiles=[.5,.95,.99]))
    if not df.IncidentNumber.is_unique or df.empty or delta.dropna().empty or delta.median()>100:
        raise ValueError('Check source identifiers and grid alignment')
    for name, keys in {
        'classification':['group_label','detailed_label','family'],
        'families':['family'], 'coverage':['location_source'],
        'property':['PropertyCategory','PropertyType'], 'borough':['IncGeo_BoroughName'],
        'month':['month'], 'hour':['hour'], 'borough_month':['IncGeo_BoroughName','month']
    }.items():
        if name in ('property','borough','month','hour','borough_month'):
            keys = ['group_label','detailed_label',*keys]
        out = df.groupby(keys,dropna=False).size().reset_index(name='incidents')
        if out.incidents.sum()!=len(df):
            raise ValueError(name)
        out.sort_values('incidents',ascending=False).to_csv(folder/(name+'.csv'),index=False)
    cols = ['IncidentNumber','family','grid_lat','grid_lon','map_lat','map_lon','location_source']
    df[cols].to_sql('stage_features',db,index=False,if_exists='replace',chunksize=5000)
    with db:
        db.execute('BEGIN')
        db.execute('DROP VIEW IF EXISTS lfb_analysis')
        db.execute('DROP TABLE IF EXISTS lfb_features')
        db.execute('ALTER TABLE stage_features RENAME TO lfb_features')
        db.execute('CREATE UNIQUE INDEX feature_key ON lfb_features(IncidentNumber)')
        db.execute('CREATE VIEW lfb_analysis AS SELECT * FROM lfb_classified JOIN lfb_features USING(IncidentNumber)')


if __name__ == '__main__':
    with sqlite3.connect('file:data/hazardwatch.sqlite?mode=rw',uri=True) as conn:
        build(conn,Path('data/results/analysis'))
