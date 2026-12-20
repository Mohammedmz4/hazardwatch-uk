CREATE TABLE IF NOT EXISTS env_sites (
 measure TEXT PRIMARY KEY NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('level','flow','rainfall','groundwater')),
 station TEXT NOT NULL,label TEXT NOT NULL,lat REAL NOT NULL,lon REAL NOT NULL,
 unit TEXT NOT NULL,period_s INTEGER NOT NULL CHECK(period_s>0),qualifier TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS env_observations (
 id INTEGER PRIMARY KEY, measure TEXT NOT NULL REFERENCES env_sites(measure),
 observed_utc TEXT NOT NULL,reading REAL NOT NULL,
 available_utc TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX IF NOT EXISTS env_by_time ON env_observations(measure,observed_utc,id);

CREATE TABLE IF NOT EXISTS env_polls (
 slot_utc TEXT PRIMARY KEY NOT NULL,
 recorded_utc TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
 details TEXT NOT NULL CHECK(json_valid(details))
);

CREATE VIEW IF NOT EXISTS env_health AS
SELECT s.kind,s.label,s.station,s.measure,s.unit,p.slot_utc,p.recorded_utc,
 json_extract(g.value,'$[1]') AS latest_utc,
 CASE WHEN julianday('now')-julianday(p.recorded_utc)>90.0/1440 THEN 'collector stale'
      ELSE json_extract(g.value,'$[2]') END AS status,
 json_extract(g.value,'$[3]') AS error
FROM env_polls p,json_each(p.details) g
JOIN env_sites s ON s.measure=json_extract(g.value,'$[0]')
WHERE p.slot_utc=(SELECT max(slot_utc) FROM env_polls);

CREATE VIEW IF NOT EXISTS env_readings AS
SELECT s.kind,s.station,s.label,s.lat,s.lon,s.unit,s.period_s,s.qualifier,
 o.measure,o.observed_utc,o.available_utc,o.reading
FROM env_observations o JOIN env_sites s ON s.measure=o.measure
WHERE o.id=(SELECT max(r.id) FROM env_observations r
            WHERE r.measure=o.measure AND r.observed_utc=o.observed_utc);

CREATE VIEW IF NOT EXISTS env_river_levels AS SELECT * FROM env_readings WHERE kind='level';
CREATE VIEW IF NOT EXISTS env_river_flows AS SELECT * FROM env_readings WHERE kind='flow';
CREATE VIEW IF NOT EXISTS env_groundwater AS SELECT * FROM env_readings WHERE kind='groundwater';
CREATE VIEW IF NOT EXISTS env_rainfall AS SELECT * FROM env_readings WHERE kind='rainfall';

CREATE VIEW IF NOT EXISTS env_rain_hourly AS
SELECT measure,label,strftime('%Y-%m-%dT%H:00:00Z',observed_utc,'-1 second') AS start_utc,
 count(*) AS samples,CASE WHEN count(*)=4 THEN round(sum(reading),3) END AS rain_mm,
 max(available_utc) AS available_utc
FROM env_rainfall WHERE period_s=900 AND unit='mm'
 AND strftime('%M:%S',observed_utc) IN ('00:00','15:00','30:00','45:00')
GROUP BY measure,label,start_utc;

SELECT count(*) AS saved_polls FROM env_polls;
