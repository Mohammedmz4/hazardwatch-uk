"""London day and month summaries with explicitly incomplete observation periods."""
from pathlib import Path
import sqlite3
from contextlib import closing
import pandas as pd

REFERENCE = Path(__file__).resolve().parents[1]/'reference'


def summarise(observed, holidays, met):
    daily = observed.set_index('day').sort_index()
    daily.index = pd.to_datetime(daily.index)
    daily = daily.reindex(pd.date_range(daily.index.min(),daily.index.max(),name='day'))
    daily['observed'] = daily.incidents.notna()
    daily['weekday'] = daily.index.day_name()
    daily['weekend'] = daily.index.dayofweek >= 5
    daily['holiday'] = daily.index.strftime('%Y-%m-%d').map(holidays.set_index('date').title)
    daily['month'] = daily.index.strftime('%Y-%m')
    monthly = daily.groupby('month').agg(days_observed=('observed','sum'),
        incidents=('incidents','sum'), fires=('fires','sum'), flooding=('flooding','sum'))
    monthly['complete'] = monthly.days_observed.eq(pd.to_datetime(monthly.index).days_in_month)
    monthly['flooding_per_observed_day'] = (monthly.flooding/monthly.days_observed).round(2)
    return daily, monthly.join(met.set_index('month'),validate='one_to_one')


if __name__ == '__main__':
    dest = Path('data/phase2')
    dest.mkdir(parents=True,exist_ok=True)
    with closing(sqlite3.connect('file:data/hazardwatch.sqlite?mode=ro',uri=True)) as db:
        observed = pd.read_sql_query("""SELECT call_date AS day,count(*) incidents,
            sum(fire) fires,sum(family='Flooding') flooding FROM lfb_analysis GROUP BY 1""",db)
    holidays = pd.read_csv(REFERENCE/'holidays.csv')
    met = pd.read_csv(REFERENCE/'heathrow.csv')
    if observed.day.min()<'2023-11-01' or observed.day.max()>'2026-11-30':
        raise ValueError('Refresh the fixed reference extracts before analysing a different snapshot')
    daily, monthly = summarise(observed, holidays, met)
    daily.to_csv(dest/'london_days.csv')
    monthly.to_csv(dest/'heathrow_months.csv')
    print('Bank holidays, attendances',daily.holiday.count(),daily.loc[daily.holiday.notna(),'incidents'].sum())
    print('Complete months',monthly.complete.sum())
    print(monthly.loc[monthly.complete].nlargest(3,'rain_mm').to_string())
