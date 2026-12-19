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
