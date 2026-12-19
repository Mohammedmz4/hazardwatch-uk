"""Retrospective Phase 2 features at calendar-day, borough-day and grid-hour grain."""
import io
import zipfile
import numpy as np
import pandas as pd


def population(blob, codes):
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        path = next(p for p in z.namelist() if 'ltla' in p.lower() and p.lower().endswith('.csv'))
        with z.open(path) as stream:
            data = pd.read_csv(stream,encoding='utf-8-sig')
    key = next(c for c in data if data[c].isin(codes).any())
    data = data.set_index(key).reindex(codes)
    # TS001 has total, household and communal residents. Check the partition.
    numeric = data.apply(pd.to_numeric,errors='coerce').dropna(axis=1)
    numeric = numeric.loc[:,numeric.nunique()>1]
    if len(numeric.columns)!=3 or not (numeric.sum(axis=1)==2*numeric.max(axis=1)).all():
        raise ValueError(f'Check Census TS001 resident totals: {data.columns.tolist()}')
    totals = numeric.max(axis=1)
    if not totals.gt(0).all():
        raise ValueError('Missing borough population')
    return totals.astype(int).to_dict()


def history(observations, boroughs, start, end):
    days = pd.date_range(start,end)
    records = pd.DataFrame(observations,columns=['borough','day','n'])
    records['day'] = pd.to_datetime(records.day)
    matrix = records.pivot(index='day',columns='borough',values='n')
    if set(matrix.columns)!=set(boroughs):
        raise ValueError('Unexpected boroughs in historical data')
    # Only infer a zero when other London attendances establish day coverage.
    matrix = matrix.fillna(0).reindex(days)
    prior = matrix.shift(1).rolling(28,min_periods=28).sum()
    for borough in boroughs:
        for d,n,p in zip(days,matrix[borough],prior[borough]):
            yield borough,d.date(),None if pd.isna(n) else int(n),None if pd.isna(p) else int(p)


def rolling(cell):
    # Strictly earlier hours, independent of attendance frequency.
    previous = cell.shift(1)
    out = pd.DataFrame(index=cell.index)
    for hours in (24,72):
        out[f'rain_{hours}'] = previous.rain.rolling(hours).sum().round(3)
    out['change'] = previous.temp.diff(24).round(2)
    out['wind'] = previous.gust >= 20
    out['heat'] = previous.temp >= 30
    out['freeze'] = previous.temp <= 0
    return out


def weather_features(records):
    frame = pd.DataFrame(records,columns=['lat','lon','utc','temp','humidity','rain','wind','pressure','gust'])
    for (lat,lon), cell in frame.groupby(['lat','lon']):
        cell = cell.sort_values('utc').set_index('utc')
        if not cell.index.to_series().diff().iloc[1:].eq(pd.Timedelta(hours=1)).all():
            raise ValueError('Non-contiguous weather series')
        out = rolling(cell)
        for stamp,values in zip(out.index[72:],out.iloc[72:].itertuples(index=False,name=None)):
            if not np.isfinite(values[:3]).all():
                raise ValueError('Incomplete weather window')
            yield lat,lon,stamp.to_pydatetime(),*values


def publish_features(db,geo,days,weather,populations):
    observations = db.execute("""SELECT borough,call_date,count(*) FROM hw_cloud.incidents
        GROUP BY borough,call_date""").fetchall()
    db.execute("""CREATE TABLE IF NOT EXISTS hw_cloud.day_counts(
        borough text,day date,n integer,prior_28d integer,PRIMARY KEY(borough,day))""")
    db.execute("""CREATE TABLE IF NOT EXISTS hw_cloud.weather_history(
        lat real,lon real,utc_hour timestamptz,rain_prev_24h_mm real,rain_prev_72h_mm real,
        temp_change_24h_c real,high_gust boolean,hot boolean,freezing boolean,
        PRIMARY KEY(lat,lon,utc_hour))""")
    db.execute("""CREATE TABLE IF NOT EXISTS hw_cloud.residents(
        code text PRIMARY KEY,population_2021 integer NOT NULL CHECK(population_2021>0))""")
    db.execute('TRUNCATE hw_cloud.day_counts,hw_cloud.weather_history,hw_cloud.residents')
    with db.cursor() as cur:
        for table, rows in [('residents',populations.items()),
                            ('day_counts',history(observations,geo.borough,days[0][0],days[-1][0])),
                            ('weather_history',weather_features(weather))]:
            with cur.copy(f'COPY hw_cloud.{table} FROM STDIN') as copy:
                for row in rows:
                    copy.write_row(row)
    db.execute("""CREATE OR REPLACE VIEW hw_cloud.borough_days AS
        WITH geography AS MATERIALIZED (
            SELECT b.borough,b.code,b.density_2021,r.population_2021,
                ST_Area(b.boundary::geography)/1e6 AS area_km2
            FROM hw_cloud.borough_context b JOIN hw_cloud.residents r USING(code))
        SELECT d.*,g.code,g.density_2021,g.population_2021,g.area_km2,
            d.n*100000.0/g.population_2021 AS attendances_per_100k
        FROM hw_cloud.day_counts d JOIN geography g USING(borough)""")
    db.execute("""CREATE OR REPLACE VIEW hw_cloud.features AS
        SELECT e.*,extract(month FROM e.call_date)::integer AS month_number,
            (ARRAY['winter','spring','summer','autumn'])[1+(extract(month FROM e.call_date)::int % 12)/3] AS season,
            e.iso_weekday>=6 AS weekend,e.holiday IS NOT NULL AS bank_holiday,
            (e.iso_weekday<=5 AND e.holiday IS NULL AND
              (e.local_hour BETWEEN 7 AND 9 OR e.local_hour BETWEEN 16 AND 18)) AS commute_window,
            sin(2*pi()*e.local_hour/24) AS hour_sin,cos(2*pi()*e.local_hour/24) AS hour_cos,
            sin(2*pi()*(e.iso_weekday-1)/7) AS weekday_sin,
            cos(2*pi()*(e.iso_weekday-1)/7) AS weekday_cos,
            d.population_2021,d.area_km2,d.prior_28d,
            h.rain_prev_24h_mm,h.rain_prev_72h_mm,h.temp_change_24h_c,h.high_gust,h.hot,h.freezing
        FROM hw_cloud.enriched e LEFT JOIN hw_cloud.borough_days d
          ON d.day=e.call_date AND d.borough=e.borough
        LEFT JOIN hw_cloud.borough_context b ON b.code=e.code
        LEFT JOIN hw_cloud.weather_history h ON h.lat=b.lat AND h.lon=b.lon AND h.utc_hour=e.utc_hour""")
    totals = db.execute("""SELECT count(*),count(DISTINCT incident_id),count(population_2021),
        count(*) FILTER(WHERE area_km2>0), count(call_utc),count(rain_prev_72h_mm),
        count(*) FILTER(WHERE rain_prev_24h_mm>rain_prev_72h_mm),count(prior_28d)
        FROM hw_cloud.features""").fetchone()
    expected = sum(n for _,_,n in observations)
    if totals[:4]!=(expected,)*4 or totals[4]!=totals[5] or totals[6] or not totals[7]:
        raise ValueError(f'Feature coverage check failed {totals}')
    return totals
