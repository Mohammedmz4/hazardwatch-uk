"""Replay the deployed collector's upsert against a disposable SQLite database."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import sqlite3
import unittest

CLOUD = Path(__file__).resolve().parents[1]/'cloud'
WRITE = re.search(r'prepare\(`(INSERT INTO ea_snapshot.*?)`\)',(CLOUD/'floods.mjs').read_text(),re.S)[1]


class FloodArchive(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.executescript((CLOUD/'d1.sql').read_text())
        self.start = datetime.now(timezone.utc)-timedelta(hours=3)

    def migrate(self):
        for name in ('archive.sql','archive-analysis.sql'):
            self.db.executescript((CLOUD/name).read_text())

    def poll(self,minutes,*levels):
        stamp = (self.start+timedelta(minutes=minutes)).isoformat(timespec='milliseconds').replace('+00:00','Z')
        payload = [dict(floodAreaID=str(i),severityLevel=v,timeRaised='2026-01-01T00:00:00',description='Test river')
                   for i,v in enumerate(levels)]
        self.db.execute(WRITE,(stamp,json.dumps(payload)))

    def rows(self,query):
        return self.db.execute(query).fetchall()

    def test_seed_existing_and_repeat(self):
        self.poll(0,3,4)
        self.migrate()
        self.poll(15,3,4)
        self.poll(15,1)
        self.poll(5,1)
        self.migrate()
        self.assertEqual(self.rows('SELECT count(*),count(areas) FROM ea_history'),[(2,1)])
        self.assertEqual(self.rows('SELECT level,count(*) FROM ea_observations GROUP BY level'),[(3,2),(4,2)])
        self.assertEqual(self.rows('SELECT status FROM ea_archive_health'),[('stale feed',)])

    def test_severity_withdrawal_absence_and_gaps(self):
        self.migrate()
        self.assertEqual(self.rows('SELECT status FROM ea_archive_health'),[('no successful poll',)])
        self.poll(0,3)
        self.poll(15,3)
        self.poll(30,2)
        self.poll(45,4)
        self.poll(60,3)
        self.poll(75)
        self.poll(90,3)
        self.poll(135,3)
        self.assertEqual(self.rows('SELECT area_count FROM ea_history WHERE area_count=0'),[(0,)])
        self.assertEqual(self.rows('SELECT minutes_between FROM ea_gaps'),[(45,)])
        self.assertEqual(self.rows('SELECT level,observed_minutes,end_reason,following_level '
                                   'FROM ea_alert_intervals ORDER BY first_seen'),[
            (3,15,'severity change',2),(2,0,'withdrawn',4),(3,0,'absent',None),
            (3,0,'gap',None),(3,0,'last observation',None)])

    def test_storage_guard_preserves_current_feed(self):
        self.migrate()
        self.poll(0,3)
        self.db.execute('UPDATE ea_history SET estimated_bytes=200000000')
        self.poll(179,2,4)
        self.assertEqual(self.rows('SELECT status FROM ea_archive_health'),[('archive behind',)])
        self.assertEqual(self.rows('SELECT level FROM ea_active'),[(2,)])
        self.assertEqual(self.rows('SELECT count(*) FROM ea_history'),[(1,)])

    def test_regular_day_and_empty_success(self):
        self.migrate()
        self.start = datetime(2026,8,1,tzinfo=timezone.utc)
        for i in range(96):
            self.poll(15*i,3,3,3,3,4,4)
        self.assertEqual(self.rows('SELECT count(*),count(areas) FROM ea_history'),[(96,1)])
        self.assertEqual(self.rows('SELECT count(*) FROM ea_observations'),[(576,)])
        self.poll(1440)
        self.assertEqual(self.rows('SELECT count(*) FROM ea_alert_intervals WHERE end_reason=\'absent\''),[(4,)])
        self.assertEqual(self.rows('SELECT area_count FROM ea_status'),[(0,)])

    def test_pause_resume_without_reusing_changed_payload(self):
        self.migrate()
        self.poll(0,3)
        self.db.executescript((CLOUD/'archive-pause.sql').read_text())
        self.poll(15,2)
        self.assertEqual(self.rows('SELECT status FROM ea_archive_health'),[('archive behind',)])
        self.migrate()
        self.poll(30,2)
        self.db.executescript((CLOUD/'archive-check.sql').read_text())
        self.assertEqual(self.rows('SELECT level FROM ea_observations ORDER BY fetched_utc'),[(3,),(2,)])
        self.assertEqual(self.rows('SELECT minutes_between FROM ea_gaps'),[(30,)])
