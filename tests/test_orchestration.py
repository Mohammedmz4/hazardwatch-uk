from contextlib import closing
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from hazardwatch.floods import save
from hazardwatch.ops import fresh


class WarningHealth(unittest.TestCase):
    def test_missing_stale_and_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'floods.sqlite'
            with self.assertRaises(sqlite3.OperationalError):
                fresh(path)
            with closing(sqlite3.connect(path)) as db:
                now = datetime.now(timezone.utc)
                save(db,{'items':[]},(now-timedelta(minutes=31)).isoformat())
                with self.assertRaises(ValueError):
                    fresh(path)
                save(db,{'items':[]},now.isoformat())
                fresh(path)
