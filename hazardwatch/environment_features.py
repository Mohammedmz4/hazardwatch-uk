"""Point-in-time London weather and gauge inputs for research."""
import argparse
from datetime import date, datetime, time, timedelta, timezone
import json
import math
from pathlib import Path
import subprocess
from zoneinfo import ZoneInfo

LONDON = ZoneInfo('Europe/London')
UTC = timezone.utc
HOUR = timedelta(hours=1)
MAX_AGE = dict(level=3, flow=6, groundwater=48, rainfall=6)


def issue(day):
    return datetime.combine(day-timedelta(days=1),time(18),LONDON).astimezone(UTC)


def stamp(moment):
    return moment.astimezone(UTC).isoformat(timespec='milliseconds').replace('+00:00','Z')


def gauge_sql(cutoff):
    # Limit the range per indexed measure before ranking revisions.
    end = stamp(cutoff)
    start = stamp(cutoff-73*HOUR)
    return f"""WITH eligible AS (
      SELECT o.measure,o.observed_utc,o.available_utc,o.reading,
        row_number() OVER (PARTITION BY o.measure,o.observed_utc
          ORDER BY o.available_utc DESC,o.id DESC) AS revision
      FROM env_sites s CROSS JOIN env_observations o
      WHERE o.measure=s.measure AND o.observed_utc BETWEEN '{start}' AND '{end}'
        AND o.available_utc <= '{end}')
    SELECT s.measure,s.kind,s.label,s.unit,s.period_s,e.observed_utc,e.available_utc,e.reading
    FROM env_sites s LEFT JOIN eligible e ON s.measure=e.measure AND e.revision=1
    ORDER BY s.measure,e.observed_utc"""


def gauge_features(rows, cutoff):
    groups = {}
    for row in rows:
        meta = tuple(row[k] for k in ('measure','kind','label','unit','period_s'))
        readings = groups.setdefault(meta,{})
        if row['observed_utc'] is None:
            continue
        observed = datetime.fromisoformat(row['observed_utc'].replace('Z','+00:00'))
        available = datetime.fromisoformat(row['available_utc'].replace('Z','+00:00'))
        if observed > cutoff or available > cutoff:
            raise ValueError('Future gauge input')
        value = row['reading']
        if observed in readings or not math.isfinite(value) or (meta[1]=='rainfall' and value<0):
            raise ValueError('Invalid or duplicate gauge input')
        readings[observed] = value
    output = []
    for (measure,kind,label,unit,period),values in groups.items():
        latest = max(values,default=None)
        fresh = latest is not None and cutoff-latest <= MAX_AGE[kind]*HOUR
        result = dict(measure=measure,kind=kind,label=label,unit=unit,
                      observed_utc=stamp(latest) if latest else None,
                      status='fresh' if fresh else 'stale' if latest else 'missing',
                      reading=values[latest] if fresh else None)
        if kind=='rainfall':
            if (unit,period)!=('mm',900):
                raise ValueError('Rainfall requires 15-minute totals in mm')
            # The collector polls at :23. Use a common endpoint one hour before issue.
            end = cutoff.replace(minute=0,second=0,microsecond=0)-HOUR
            result['rain_end_utc'] = stamp(end)
            for hours in (1,6,24,72):
                samples = [values.get(end-i*timedelta(minutes=15)) for i in range(hours*4)]
                result[f'rain_{hours}h_mm'] = None if None in samples else math.fsum(samples)
        else:
            for hours in (1,6,24):
                prior = values.get(latest-hours*HOUR) if fresh else None
                result[f'change_{hours}h'] = values[latest]-prior if prior is not None else None
        output.append(result)
    return output


def weather_sql(day, cutoff):
    return f"""SELECT day,borough,issued_utc,available_utc,forecast_rain_mm,
        forecast_max_c,forecast_gust_ms FROM wx_forecasts
        WHERE slot_utc >= '{stamp(cutoff-8*24*HOUR)}' AND day='{day.isoformat()}'
        AND available_utc <= '{stamp(cutoff)}' ORDER BY borough,issued_utc"""


def weather_features(rows, day, cutoff):
    if not rows:
        return []
    import pandas as pd
    from .forecast_weather import as_of_weather, KEYS
    from .retrain import BOROUGHS
    frame = pd.DataFrame(rows)
    if set(frame.borough)!=BOROUGHS or not frame.day.eq(day.isoformat()).all():
        raise ValueError('Expected all London boroughs for the target day')
    frame = frame[pd.to_datetime(frame.available_utc,utc=True,format='ISO8601')<=cutoff]
    if frame.empty:
        return []
    keys = pd.DataFrame(dict(day=pd.Timestamp(day),borough=sorted(BOROUGHS)))
    values = as_of_weather(frame,keys)
    latest = frame.sort_values(['issued_utc','available_utc']).drop_duplicates(KEYS,keep='last')
    info = latest.set_index('borough').loc[keys.borough,['issued_utc','available_utc']].reset_index()
    return info.join(values).to_dict('records')


def query(database,sql):
    raw = subprocess.check_output(['npx','--offline','--yes','wrangler@4','d1','execute',
                                   'hazardwatch-'+database,'--remote','--json','--command',sql],
                                  timeout=90,stdin=subprocess.DEVNULL)
    return json.loads(raw)[0]['results']


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('day',type=date.fromisoformat,nargs='?')
    parser.add_argument('--preview',action='store_true')
    args = parser.parse_args()
    now = datetime.now(UTC)
    today = now.astimezone(LONDON).date()
    day = args.day or today+timedelta(days=int(now.astimezone(LONDON).hour>=18))
    if args.preview:
        if args.day:
            parser.error('Preview uses the next open issue automatically')
        day += timedelta(days=1)
        cutoff = now
    else:
        cutoff = issue(day)
        if cutoff>now:
            parser.error('Issue time has not passed. Use --preview for provisional data.')
    gauges = gauge_features(query('environment',gauge_sql(cutoff)),cutoff)
    weather = weather_features(query('weather',weather_sql(day,cutoff)),day,cutoff)
    output = dict(day=day.isoformat(),issue_utc=stamp(issue(day)),as_of_utc=stamp(cutoff),
                  provisional=args.preview,gauges=gauges,weather=weather)
    root = Path('data/london/features')
    root.mkdir(parents=True,exist_ok=True)
    path = root/('preview.json' if args.preview else day.isoformat()+'.json')
    path.write_text(json.dumps(output,indent=2,allow_nan=False))
    print('Provisional' if args.preview else 'As of issue',stamp(cutoff),'for',day)
    print(sum(g['status']=='fresh' for g in gauges),'fresh gauges out of',len(gauges))
    print(len(weather),'borough forecasts available')
    print(path)


if __name__=='__main__':
    main()
