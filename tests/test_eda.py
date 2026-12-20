import unittest
import pandas as pd
from hazardwatch.eda import validate, QUERIES, LOCAL
import sqlite3
from pathlib import Path
from hazardwatch.etl import clean,read


class Aggregation(unittest.TestCase):
    def test_one_official_sample(self):
        sample=clean(read(Path(__file__).with_name('lfb.csv')))
        sample['family']=sample.IncidentGroup
        sample['group_label']=sample.IncidentGroup
        db=sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        sample.to_sql('lfb_analysis',db,index=False)
        result={name:pd.read_sql('WITH base AS ('+LOCAL+') '+sql,db)
                for name,sql in QUERIES.items()}
        self.assertEqual(result['daily'].alarms.sum(),1)
        self.assertEqual(result['quality'].ids.iloc[0],1)
        self.assertEqual(result['grid'].incidents.sum(),1)
        with self.assertRaisesRegex(ValueError,'coverage'):
            validate(result)

    def test_weather_boundary(self):
        dates = pd.date_range('2026-10-24','2026-10-26').date
        e = pd.DataFrame({'borough':list(range(33))*3, 'day':dates.repeat(33),
                          'hours':[24]*33+[25]*33+[23]*33, 'population_2021':100,
                          'missing_midnight':[False]*66+[True]*33,
                          'incidents':1,'fires':0,'flooding':0})
        fields = ['rain_mm','max_c','gust_ms','rh_pct','pressure_hpa','wind_ms']
        e[fields] = 1.0
        tables = {'quality':pd.DataFrame([dict(incidents=99,ids=99,mapped=99,
                  boroughs=33,first_day=dates[0],last_day=dates[-1])]),
                  'daily':pd.DataFrame([dict(fires=0,flooding=0)]),'exposure':e}
        validate(tables)
        self.assertTrue(e.iloc[66:][fields].isna().all().all())
        self.assertTrue(e.iloc[:66][fields].eq(1).all().all())
        self.assertEqual(e.incidents.sum(),99)
        for row,key,value,reason in [(66,'missing_midnight',False,'hours'),
                                     (33,'hours',24,'hours'),(0,'population_2021',0,'population')]:
            old = e.loc[row,key]
            e.loc[row,key] = value
            with self.assertRaisesRegex(ValueError,reason):
                validate(tables)
            e.loc[row,key] = old
