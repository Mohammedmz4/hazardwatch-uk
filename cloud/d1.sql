CREATE TABLE IF NOT EXISTS ea_snapshot (
 id INTEGER PRIMARY KEY CHECK(id=1), fetched_utc TEXT NOT NULL,
 areas TEXT NOT NULL CHECK(json_valid(areas))
);
CREATE VIEW IF NOT EXISTS ea_status AS
 SELECT fetched_utc,json_array_length(areas) AS area_count,
 CASE WHEN julianday(fetched_utc) BETWEEN julianday('now','-30 minutes') AND julianday('now')
 THEN 'fresh' ELSE 'stale' END AS status FROM ea_snapshot;
CREATE VIEW IF NOT EXISTS ea_active AS
 SELECT fetched_utc,json_extract(value,'$.floodAreaID') AS area,
 json_extract(value,'$.severityLevel') AS level,json_extract(value,'$.timeRaised') AS raised,
 json_extract(value,'$.description') AS description
 FROM ea_snapshot,json_each(areas)
 WHERE julianday(fetched_utc) BETWEEN julianday('now','-30 minutes') AND julianday('now')
 AND json_extract(value,'$.severityLevel') BETWEEN 1 AND 3;
