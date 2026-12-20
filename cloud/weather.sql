CREATE TABLE IF NOT EXISTS wx_batches (
 kind TEXT NOT NULL CHECK(kind IN ('model','station','forecast')),
 slot_utc TEXT NOT NULL,
 requested_utc TEXT NOT NULL,
 available_utc TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
 payload TEXT NOT NULL CHECK(json_valid(payload) AND json_type(payload)='array'
    AND ((kind='station' AND json_array_length(payload) BETWEEN 1 AND 4)
          OR (kind<>'station' AND json_array_length(payload)=33))),
 PRIMARY KEY(kind,slot_utc)
);

CREATE TABLE IF NOT EXISTS wx_errors (
 id INTEGER PRIMARY KEY,kind TEXT NOT NULL,slot_utc TEXT NOT NULL,reason TEXT NOT NULL,
 recorded_utc TEXT DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

CREATE VIEW IF NOT EXISTS wx_health AS
WITH sources(kind,max_minutes) AS (VALUES('model',90),('station',90),('forecast',390))
SELECT s.kind,b.slot_utc,b.available_utc,json_array_length(b.payload) AS locations,
 CASE WHEN b.slot_utc IS NULL THEN 'waiting'
      WHEN (julianday('now')-julianday(b.slot_utc))*1440 NOT BETWEEN 0 AND s.max_minutes THEN 'stale'
      WHEN s.kind='station' AND json_array_length(b.payload)<4 THEN 'partial'
      ELSE 'fresh' END AS status
FROM sources s LEFT JOIN wx_batches b ON b.kind=s.kind
 AND b.slot_utc=(SELECT max(slot_utc) FROM wx_batches WHERE kind=s.kind);

CREATE VIEW IF NOT EXISTS wx_hourly AS
SELECT b.slot_utc,b.available_utc,
 json_extract(j.value,'$[0]') AS borough,json_extract(j.value,'$[1]') AS grid_lat,
 json_extract(j.value,'$[2]') AS grid_lon,json_extract(j.value,'$[3]') AS temperature_c,
 json_extract(j.value,'$[4]') AS humidity_pct,json_extract(j.value,'$[5]') AS rain_mm,
 json_extract(j.value,'$[6]') AS pressure_msl_hpa,json_extract(j.value,'$[7]') AS wind_ms,
 json_extract(j.value,'$[8]') AS direction_deg,json_extract(j.value,'$[9]') AS gust_ms,
 json_extract(j.value,'$[10]') AS cloud_pct
FROM wx_batches b,json_each(b.payload) j WHERE b.kind='model';

CREATE VIEW IF NOT EXISTS wx_stations AS
SELECT b.slot_utc,b.available_utc,json_extract(j.value,'$[0]') AS station,
 json_extract(j.value,'$[1]') AS observed_utc,json_extract(j.value,'$[2]') AS temperature_c,
 json_extract(j.value,'$[3]') AS dewpoint_c,json_extract(j.value,'$[4]') AS direction,
 json_extract(j.value,'$[5]') AS wind_knots,json_extract(j.value,'$[6]') AS gust_knots,
 json_extract(j.value,'$[7]') AS altimeter_hpa,
 json_extract(j.value,'$[8]') AS local_day
FROM wx_batches b,json_each(b.payload) j WHERE b.kind='station';

CREATE VIEW IF NOT EXISTS wx_forecasts AS
SELECT b.slot_utc,b.requested_utc AS issued_utc,b.available_utc,
 json_extract(j.value,'$[0]') AS borough,json_extract(j.value,'$[1]') AS grid_lat,
 json_extract(j.value,'$[2]') AS grid_lon,CAST(d.key AS INTEGER)+1 AS lead_days,
 json_extract(d.value,'$[0]') AS day,json_extract(d.value,'$[1]') AS forecast_max_c,
 json_extract(d.value,'$[2]') AS forecast_rain_mm,json_extract(d.value,'$[3]') AS forecast_gust_ms
FROM wx_batches b,json_each(b.payload) j,json_each(j.value,'$[3]') d WHERE b.kind='forecast';

CREATE VIEW IF NOT EXISTS wx_daily_accuracy AS
WITH sites(station,borough) AS (
 VALUES ('EGLL','HILLINGDON'),('EGWU','HILLINGDON'),('EGLC','NEWHAM'),('EGKB','BROMLEY')
), measured AS (
 SELECT station,local_day,count(DISTINCT substr(observed_utc,1,13)) AS sampled_hours,
        max(temperature_c) AS sampled_max_c
 FROM wx_stations
 WHERE local_day < date('now')
 GROUP BY station,local_day
 HAVING count(DISTINCT substr(observed_utc,1,13))>=20
)
SELECT m.local_day AS day,s.station,s.borough,m.sampled_hours,m.sampled_max_c,
 f.forecast_max_c,round(abs(f.forecast_max_c-m.sampled_max_c),2) AS absolute_error_c
FROM measured m JOIN sites s ON m.station=s.station
JOIN wx_forecasts f ON f.day=m.local_day AND f.borough=s.borough
WHERE f.lead_days=1 AND substr(f.slot_utc,12,2)='12'
 AND julianday(f.available_utc)<julianday(f.day,'-7 hours');

SELECT * FROM wx_health;
