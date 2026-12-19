import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
import pandas as pd
from hazardwatch.analysis import classify, build
from hazardwatch.grid import convert
from hazardwatch.floods import save
from hazardwatch.etl import read, clean, publish


class AnalysisTests(unittest.TestCase):
    def test_lfb_reference(self):
        lat,lon = convert(527184,189488)
        self.assertAlmostEqual(lat,51.58990022,places=4)
        self.assertAlmostEqual(lon,-0.165452578,places=4)

    def test_labels(self):
        labels = pd.DataFrame({'group_label':['Special Service']*2,
                               'detailed_label':['Spills and Leaks (not RTC)','Hazardous Materials incident']})
        self.assertEqual(classify(labels).tolist(),['Spills and leaks','Hazardous materials'])

    def test_refresh(self):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        df = clean(read(Path(__file__).with_name('lfb.csv')))
        publish(df,db,months=1)
        with TemporaryDirectory() as root:
            build(db,Path(root))
        self.assertEqual(db.execute('SELECT family,location_source FROM lfb_analysis').fetchone(),
                         ('False Alarm','published'))
        publish(df,db,months=1)
        self.assertFalse(db.execute("SELECT name FROM sqlite_master WHERE name='lfb_features'").fetchone())

    def test_snapshot(self):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        save(db,{'items':[]},'2026-01-01T00:00:00Z')
        with self.assertRaises(ValueError):
            save(db,{'items':None},'')
        self.assertEqual(db.execute('SELECT count(*) FROM ea_sync').fetchone(),(1,))
