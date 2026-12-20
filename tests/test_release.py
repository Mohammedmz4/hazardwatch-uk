from datetime import date
import unittest

from hazardwatch.release import latest_month, decision


class LondonRelease(unittest.TestCase):
    def test_current_new_and_repair(self):
        month = latest_month({'resources':{
            'a':dict(title='LFB Incident Data from 2009'),
            'b':dict(title='Incident metadata'),
            'c':dict(title='LFB Incident Data 2018',timeframe={'to':'2023-12'}),
            'd':dict(title='LFB Incident data from 2024',timeframe={'to':'2026-10'})}})
        current = date(2026,10,30)
        previous = date(2026,9,30)
        self.assertEqual(decision(month,current,current),'current')
        self.assertEqual(decision(month,previous,previous),'refresh')
        self.assertEqual(decision(month,current,previous),'enrich')
        with self.assertRaises(ValueError):
            decision(month,date(2026,11,1),current)

    def test_missing_release(self):
        for resources in [{},{'a':dict(title='LFB Incident data',timeframe=None)}]:
            with self.assertRaises(ValueError):
                latest_month({'resources':resources})
