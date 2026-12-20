import gzip
import io
import requests
from urllib3.response import HTTPResponse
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
        session.get.return_value=self.response(self.source)
        with tempfile.TemporaryDirectory() as folder:
            first=fetch(session,FIRST,self.sites,Path(folder))
            self.assertEqual(fetch(session,FIRST,self.sites,Path(folder)),first)
            self.assertNotIn('available_utc',first)
            session.get.assert_called_once()

    @staticmethod
    def response(body,status=200):
        response = requests.Response()
        response.status_code = status
        response.raw = HTTPResponse(body=io.BytesIO(gzip.compress(body.encode())),
                                    headers={'Content-Encoding':'gzip'},preload_content=False)
        return response

    @patch('hazardwatch.gauge_archive.time.sleep')
    def test_compressed_full_fallback_and_final_line(self,_):
        session = MagicMock()
        body = '\ufeffdateTime,measure,value,label\r\n'+('2023-11-01T00:00:00Z,OTHER,0,x\r\n'*3000)
        body += '2023-11-01T00:00:00Z,L,3,station'
        session.get.side_effect=[self.response('',404),self.response(body)]
        with tempfile.TemporaryDirectory() as folder:
            result=fetch(session,FIRST,self.sites,Path(folder))
            self.assertEqual(result['source_rows'],3001)
            self.assertIn('readings-full-',result['source'])
            self.assertEqual(list(result['readings']['L'].values()),[3])

    def test_both_missing(self):
        session=MagicMock()
        session.get.side_effect=[self.response('',404),self.response('',404)]
        with tempfile.TemporaryDirectory() as folder:
            self.assertIsNone(fetch(session,FIRST,self.sites,Path(folder)))
            self.assertFalse(list(Path(folder).iterdir()))

    def test_off_grid_does_not_replace_missing_slot(self):
        from hazardwatch.gauge_archive import coverage
        self.assertEqual(coverage(['2026-10-30T00:00:00Z','2026-10-30T00:04:57Z'],900),
                         (1,1,95))

    def test_hydrology_candidates(self):
        from hazardwatch.hydrology import candidates
        site = dict(station='A',kind='level',period=900,unit='mASD')
        stations = [{'@id':'https://example/stations/a','stationReference':'A'},
                    {'@id':'https://example/stations/b','stationReference':'B'}]
        row = {'@id':'https://example/measures/a-level','unitName':'mASD',
               'period':900,'qualifier':'Stage'}
        def measures(guid,prop):
            self.assertEqual((guid,prop),('a','waterLevel'))
            return [row,dict(row,unitName='mAOD'),dict(row,period=86400),
                    dict(row,qualifier='Downstream Stage')]
        self.assertEqual(candidates(site,stations,measures),[row])

    def test_hydrology_rejects_wrong_day_or_measure(self):
        from hazardwatch.hydrology import sample
        with patch('hazardwatch.hydrology.get') as get:
            row=dict(measure={'@id':'https://example/measures/a'},date=FIRST.isoformat())
            get.return_value=[row]
            self.assertEqual(sample(None,'a',FIRST),[row])
            with self.assertRaises(ValueError):
                sample(None,'b',FIRST)
            get.return_value=[dict(row,date='2026-10-30')]
            with self.assertRaises(ValueError):
                sample(None,'a',FIRST)

    def test_hydro_quality(self):
        from hazardwatch.hydro_review import acceptable
        good=dict(value=0,quality='Good')
        self.assertTrue(acceptable(good))
        for change in [dict(completeness='Incomplete'),dict(quality='Unchecked'),
                       dict(quality='Suspect'),dict(missing='10000'),dict(value=None)]:
            self.assertFalse(acceptable({**good,**change}))

    def test_range_cache(self):
        from hazardwatch.hydro_review import retrieve
        from datetime import timedelta
        import json
        with tempfile.TemporaryDirectory() as folder, patch('hazardwatch.hydro_review.FOLDER',Path(folder)),                 patch('hazardwatch.hydro_review.get') as api:
            days=[FIRST,FIRST+timedelta(days=1)]
            api.return_value=[dict(measure='a',date=d.isoformat()) for d in days]
            for _ in range(2):
                retrieve(None,dict(notation='a'),days)
            api.assert_called_once()
            self.assertEqual(json.loads((Path(folder)/f'a-{FIRST}.json').read_text())['items'],
                             api.return_value[:1])
