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


class FeatureChecks(TestCase):
    def test_previous_windows_exclude_current_value(self):
        from hazardwatch.features import rolling
        # Numerical window test only. No generated incidents or source observations.
        result = rolling(pd.DataFrame({key:range(74) for key in ['rain','temp','gust']}))
        self.assertEqual(result.rain_72[72],sum(range(72)))
        self.assertEqual(result.rain_24[72],sum(range(48,72)))
        self.assertEqual(result.change[72],24)
        self.assertTrue(pd.isna(result.rain_72[71]))
        self.assertFalse(result.wind[20])
        self.assertTrue(result.wind[21])

    def test_real_reference_day(self):
        from hazardwatch.features import history
        raw = pd.read_csv(REFERENCE.parent/'tests/lfb.csv')
        start = date(2018,1,1)
        result = list(history([(raw.IncGeo_BoroughName[0],start,len(raw))],
                              ['BARNET'],start,date(2018,1,2)))
        self.assertEqual(result[0][2:],(1,None))
        self.assertEqual(result[1][2:],(None,None))
