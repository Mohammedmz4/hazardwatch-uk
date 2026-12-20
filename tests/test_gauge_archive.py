import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock,patch

from hazardwatch.gauge_archive import FIRST,fetch,select


class ArchiveTest(unittest.TestCase):
    sites = {'L':{'kind':'level'},'R':{'kind':'rainfall'}}
    source = ('dateTime,measure,value\n'
              '2023-11-01T00:00:00Z,http://example/id/measures/L,-1\n'
              '2023-11-01T00:00:00Z,L,-1\n'
              '2023-11-01T00:15:00Z,R,0\n'
              '2023-11-01T00:30:00Z,R,-2\n'
              '2023-11-01T00:45:00Z,R,NaN\n'
              '2023-11-01T01:00:00Z,OTHER,4\n')

    def test_exact_ids_and_missing_data(self):
        result = select(io.StringIO(self.source),FIRST,self.sites)
        self.assertEqual(result['invalid']['R'],2)
        self.assertEqual(list(result['readings']['R'].values()),[0])
        self.assertEqual(list(result['readings']['L'].values()),[-1])
        self.assertNotIn('OTHER',result['readings'])

    def test_inconsistent_archive(self):
        for tail in ['2023-11-01T00:00:00Z,L,5','2023-11-02T02:00:00Z,L,1',
                     '2023-11-01T01:00:00,L,1','truncated']:
            with self.assertRaises(ValueError):
                select(io.StringIO(self.source+tail),FIRST,self.sites)

    @patch('hazardwatch.gauge_archive.time.sleep')
    def test_reuse(self,_):
        session=MagicMock()
        session.get.return_value.__enter__.return_value.raw=io.BytesIO(self.source.encode())
        with tempfile.TemporaryDirectory() as folder:
            first=fetch(session,FIRST,self.sites,Path(folder))
            self.assertEqual(fetch(session,FIRST,self.sites,Path(folder)),first)
            self.assertNotIn('available_utc',first)
            session.get.assert_called_once()
