from datetime import date, timedelta
from importlib.util import find_spec
import json
from pathlib import Path
import sqlite3
import unittest

from hazardwatch.environment_features import (HOUR, gauge_features, gauge_sql, issue,
                                                stamp, weather_features, weather_sql)


class EnvironmentFeatures(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        for name in ['environment','weather']:
            self.db.executescript(Path('cloud',name+'.sql').read_text())
        self.day = date(2026,12,22)
        self.end = issue(self.day)

    def site(self,kind,unit):
        self.db.execute("INSERT INTO env_sites VALUES(?,?,?,'Gauge',51,0,?,900,'test')",
                        (kind,kind,kind,unit))

    def reading(self,kind,time,value,delay=0):
        self.db.execute('INSERT INTO env_observations(measure,observed_utc,reading,available_utc) VALUES(?,?,?,?)',
                        (kind,stamp(time),value,stamp(self.end+delay*HOUR)))

    def gauges(self):
        return {r['kind']:r for r in gauge_features(self.db.execute(gauge_sql(self.end)),self.end)}

    def test_revisions_stale_and_missing(self):
        self.site('level','mASD')
        self.site('flow','m3/s')
        self.site('groundwater','mAOD')
        self.reading('level',self.end-HOUR,-1)
        self.reading('level',self.end,1)
        self.reading('level',self.end,2)
        self.reading('level',self.end,10,1)
        self.reading('level',self.end+HOUR,50)
        self.reading('flow',self.end-7*HOUR,5)
        g = self.gauges()
        self.assertEqual(g['level']['change_1h'],3)
        self.assertIsNone(g['level']['change_6h'])
        self.assertEqual(g['flow']['status'],'stale')
        self.assertIsNone(g['flow']['reading'])
        self.assertEqual(g['groundwater']['status'],'missing')

    def test_rain_requires_every_interval(self):
        self.site('rainfall','mm')
        for i in range(288):
            self.reading('rainfall',self.end-HOUR-i*timedelta(minutes=15),int(i>=4))
        rain = self.gauges()['rainfall']
        self.assertEqual(rain['rain_1h_mm'],0)
        self.assertEqual(rain['rain_72h_mm'],284)
        self.db.execute('DELETE FROM env_observations WHERE id=5')
        rain = self.gauges()['rainfall']
        self.assertEqual(rain['rain_1h_mm'],0)
        self.assertIsNone(rain['rain_6h_mm'])
        self.assertIsNone(rain['rain_24h_mm'])

    def test_london_clock(self):
        self.assertEqual(issue(date(2026,3,30)).hour,17)
        self.assertEqual(issue(date(2026,10,26)).hour,18)

    @unittest.skipUnless(find_spec('sklearn'),'Requires Phase 4')
    def test_forecast_as_of(self):
        from hazardwatch.retrain import BOROUGHS
        for offset in [-6,-1,1]:
            t = stamp(self.end+offset*HOUR)
            payload = [[k,51,0,[[self.day.isoformat(),10+offset,2,3]]] for k in BOROUGHS]
            self.db.execute("INSERT INTO wx_batches VALUES('forecast',?,?,?,?)",(t,t,t,json.dumps(payload)))
        rows = list(map(dict,self.db.execute(weather_sql(self.day,self.end))))
        self.assertEqual(len(rows),66)
        values = weather_features(rows,self.day,self.end)
        self.assertEqual(len(values),33)
        self.assertTrue(all(v['forecast_max_c']==9 for v in values))
        with self.assertRaises(ValueError):
            weather_features(rows[2:],self.day,self.end)
