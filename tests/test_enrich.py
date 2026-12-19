from datetime import date
from unittest import TestCase
import pandas as pd
from hazardwatch.context import REFERENCE, summarise
from hazardwatch.enrich import calendar, BOROUGHS


class ReferenceChecks(TestCase):
    def setUp(self):
        self.holidays = pd.read_csv(REFERENCE/'holidays.csv')
        self.met = pd.read_csv(REFERENCE/'heathrow.csv')

    def test_calendar(self):
        days = calendar(date(2023,11,1), date(2026,10,30), self.holidays.to_dict('records'))
        self.assertEqual(len(days),1095)
        self.assertEqual(sum(title is not None for _,_,title in days),24)
        self.assertIn((date(2024,2,29),4,None),days)
        with self.assertRaises(ValueError):
            calendar(date(2020,1,1),date(2020,12,31),self.holidays.to_dict('records'))

    def test_official_dimensions(self):
        boroughs = pd.read_csv(BOROUGHS)
        self.assertEqual(boroughs.code.nunique(),33)
        self.assertEqual(boroughs.borough.nunique(),33)
        self.assertEqual(self.met.month.nunique(),37)
        self.assertEqual(self.met.set_index('month').loc['2024-09','rain_mm'],114.8)

    def test_genuine_lfb_sample(self):
        raw = pd.read_csv(REFERENCE.parent/'tests/lfb.csv')
        day = pd.to_datetime(raw.DateOfCall,format='%d-%b-%y')
        observed = pd.DataFrame(dict(day=day,incidents=raw.IncidentNumber.notna().astype(int),
            fires=raw.IncidentGroup.eq('Fire').astype(int),
            flooding=raw.SpecialServiceType.eq('Flooding').astype(int)))
        daily,monthly = summarise(observed,self.holidays,self.met)
        self.assertEqual(daily.incidents.sum(),1)
        self.assertFalse(monthly.complete.any())
        self.assertTrue(monthly.rain_mm.isna().all())
