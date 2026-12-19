from contextlib import closing
from pathlib import Path
import sqlite3
import unittest


class CloudSnapshot(unittest.TestCase):
    def test_empty_stale_and_missing(self):
        with closing(sqlite3.connect(':memory:')) as db:
            db.executescript((Path(__file__).parents[1]/'cloud/d1.sql').read_text())
            self.assertIsNone(db.execute('SELECT * FROM ea_status').fetchone())
            db.execute("INSERT INTO ea_snapshot VALUES(1,datetime('now'),'[]')")
            self.assertEqual(db.execute('SELECT area_count,status FROM ea_status').fetchone(),(0,'fresh'))
            db.execute("UPDATE ea_snapshot SET fetched_utc=datetime('now','-31 minutes')")
            self.assertEqual(db.execute('SELECT status FROM ea_status').fetchone(),('stale',))
            self.assertEqual(db.execute('SELECT count(*) FROM ea_active').fetchone(),(0,))
