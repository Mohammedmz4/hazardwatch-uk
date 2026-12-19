import sqlite3
import unittest
from pathlib import Path
import pandas as pd
from hazardwatch.etl import clean, read, publish
from hazardwatch.reports import ingest

HERE = Path(__file__).parent


class LondonTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.frame = clean(read(HERE / 'lfb.csv'))

    def test_separation(self):
        for _ in range(2):
            ingest(self.db, HERE / 'reports.csv')
            publish(pd.concat([self.frame]*2, ignore_index=True), self.db, months=1)
        self.assertEqual(self.db.execute('SELECT count(*) FROM lfb_reports').fetchone(), (3,))
        self.assertEqual(self.db.execute('SELECT IncidentNumber,call_utc,fire,valid_lat,SpecialServiceType FROM lfb_incidents').fetchall(),
                         [('000008-01012018', '2018-01-01T00:04:25Z', 0, 51.58990022, None)])

    def test_short_window(self):
        with self.assertRaisesRegex(ValueError, 'Missing months'):
            publish(self.frame, self.db)

    def test_london_clock(self):
        from hazardwatch.etl import localise
        times = pd.Series(pd.to_datetime(['2025-03-30 01:30', '2025-10-26 01:30',
                                          '2025-07-01 12:00']))
        local = localise(times)
        self.assertEqual(local.isna().tolist(), [True, True, False])
        self.assertEqual(local.dt.tz_convert('UTC').iloc[2].hour, 11)
