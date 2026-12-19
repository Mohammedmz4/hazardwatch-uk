"""Analysis shared by the six notebooks. No database access."""
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.stats import spearmanr

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT/'data/phase3'


def load(name):
    return pd.read_csv(DATA/(name+'.csv'))


def days():
    frame = load('daily')
    frame.day = pd.to_datetime(frame.day)
    frame = frame.set_index('day').sort_index().asfreq('D')
    if (DATA/'exposure.csv').exists():
        hol = load('exposure').drop_duplicates('day').set_index('day').holiday
    else:
        dates = pd.read_csv(ROOT/'reference/holidays.csv')
        if frame.index.min().year<2023 or frame.index.max().year>2026:
            raise ValueError('Local holiday reference out of range')
        hol = dates.set_index('date').title
    frame['holiday'] = frame.index.strftime('%Y-%m-%d').map(hol)
    return frame


def month_data(d):
    met = pd.read_csv(ROOT/'reference/heathrow.csv',index_col='month')
    months = d.resample('MS').agg(days=('incidents','count'),floods=('flooding','sum'),
        peak=('flooding','max'),fires=('fires','sum'))
    months = months.loc[months.days==months.index.days_in_month].copy()
    months['flood_rate'] = months.floods/months.days
    months['fire_rate'] = months.fires/months.days
    months.index = months.index.strftime('%Y-%m')
    return months.join(met,how='inner')


def holiday_test(d):
    # Pair each holiday with a distinct nearest non-holiday of the same weekday.
    valid = d.dropna(subset=['incidents'])
    controls = valid[valid.holiday.isna()].incidents.copy()
    pairs = []
    for date,row in valid[valid.holiday.notna()].iterrows():
        available = controls[controls.index.dayofweek==date.dayofweek]
        target = min(available.index,key=lambda day:abs(day-date))
        if abs(target-date).days <= 28:
            pairs.append((date,target,row.incidents-controls.pop(target)))
    matched = pd.DataFrame(pairs,columns=['holiday','comparison','difference'])
    diff = matched.difference.to_numpy()
    if len(diff)<2:
        raise ValueError('Insufficient matched pairs')
    rng = np.random.default_rng(42)
    boot = rng.choice(diff,size=(20000,len(diff))).mean(axis=1)
    null = (rng.choice([-1,1],size=(20000,len(diff)))*diff).mean(axis=1)
    p = (1+(abs(null)>=abs(diff.mean())).sum())/(1+len(null))
    return matched, np.quantile(boot,[.025,.975]), p


def weather_stats(months):
    # Descriptive ranks, without assuming adjacent months are independent.
    x = months.copy()
    x['without_daily_peak'] = (x.floods-x.peak)/(x.days-1)
    comparisons = [('rain_mm','flood_rate'),('rain_mm','without_daily_peak'),
                   ('mean_max_c','fire_rate')]
    values = []
    for a,b in comparisons:
        sub = x[[a,b]].dropna()
        if len(sub)<6:
            continue
        rho = spearmanr(sub[a],sub[b]).statistic
        jack = [spearmanr(sub.drop(i)[a],sub.drop(i)[b]).statistic for i in sub.index]
        values.append((a,b,len(sub),rho,min(jack),max(jack)))
    return pd.DataFrame(values,columns=['exposure','outcome','months','rho','omit_one_low','omit_one_high'])


def cloud_weather():
    e = load('exposure')
    e['day'] = pd.to_datetime(e.day)
    e['yesterday_mm'] = e.sort_values('day').groupby('borough').rain_mm.shift()
    e['rain_3d_mm'] = e.groupby('borough').rain_mm.transform(lambda x:x.shift().rolling(3).sum())
    return e[e.incidents.notna()].copy()
