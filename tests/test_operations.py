import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from hazardwatch.analysis import build
from hazardwatch.backup import snapshot
from hazardwatch.quality import check
from hazardwatch.etl import read, clean, publish


class OperationalTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root/'input.sqlite'
        self.db = sqlite3.connect(self.path)
        self.addCleanup(self.db.close)
        publish(clean(read(Path(__file__).with_name('lfb.csv'))), self.db, months=1)
        build(self.db, self.root)

    def test_reopen_backup(self):
        saved = snapshot(self.path,self.root/'backups')
        with closing(sqlite3.connect(saved)) as restored:
            self.assertEqual(check(restored,months=1)['rows'],1)
            with self.assertRaises(ValueError):
                check(restored)

    def test_missing_mapping_blocks_delivery(self):
        self.db.execute('UPDATE lfb_features SET map_lon=NULL')
        with self.assertRaises(ValueError):
            check(self.db,months=1)

    def test_no_silent_empty_backup(self):
        with self.assertRaises(sqlite3.OperationalError):
            snapshot(self.root/'absent.sqlite', self.root/'backups')
        self.assertFalse(list((self.root/'backups').iterdir()))
