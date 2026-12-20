CREATE TABLE IF NOT EXISTS ea_history (
 fetched_utc TEXT PRIMARY KEY NOT NULL,
 recorded_utc TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
 source_utc TEXT NOT NULL,
 area_count INTEGER NOT NULL,
 areas TEXT CHECK(areas IS NULL OR json_valid(areas)),
 estimated_bytes INTEGER NOT NULL
);

CREATE TRIGGER IF NOT EXISTS ea_history_update
AFTER UPDATE OF fetched_utc ON ea_snapshot
WHEN NEW.fetched_utc > OLD.fetched_utc
BEGIN
 INSERT OR IGNORE INTO ea_history(fetched_utc,source_utc,area_count,areas,estimated_bytes)
 SELECT NEW.fetched_utc,
        CASE WHEN changed THEN NEW.fetched_utc ELSE previous_source END,
        json_array_length(NEW.areas),
        CASE WHEN changed THEN NEW.areas END,
        used + 512 + CASE WHEN changed THEN length(CAST(NEW.areas AS BLOB)) ELSE 0 END
 FROM (
   SELECT (NEW.areas <> OLD.areas OR h.fetched_utc IS NOT OLD.fetched_utc) AS changed,
          h.source_utc AS previous_source,coalesce(h.estimated_bytes,0) AS used
   FROM (SELECT 1) LEFT JOIN ea_history h
   ON h.fetched_utc=(SELECT max(fetched_utc) FROM ea_history)
 )
 WHERE used + 512 + length(CAST(NEW.areas AS BLOB)) < 200000000;
END;

CREATE TRIGGER IF NOT EXISTS ea_history_insert
AFTER INSERT ON ea_snapshot
BEGIN
 INSERT OR IGNORE INTO ea_history(fetched_utc,source_utc,area_count,areas,estimated_bytes)
 SELECT NEW.fetched_utc,NEW.fetched_utc,json_array_length(NEW.areas),NEW.areas,
        used + 512 + length(CAST(NEW.areas AS BLOB))
 FROM (SELECT coalesce((SELECT estimated_bytes FROM ea_history ORDER BY fetched_utc DESC LIMIT 1),0) AS used)
 WHERE used + 512 + length(CAST(NEW.areas AS BLOB)) < 200000000;
END;

INSERT OR IGNORE INTO ea_history(fetched_utc,source_utc,area_count,areas,estimated_bytes)
SELECT fetched_utc,fetched_utc,json_array_length(areas),areas,512+length(CAST(areas AS BLOB))
FROM ea_snapshot WHERE NOT EXISTS (SELECT 1 FROM ea_history);

CREATE VIEW IF NOT EXISTS ea_archive_health AS
SELECT s.fetched_utc AS live_utc,h.fetched_utc AS archived_utc,h.recorded_utc,
       h.area_count,h.estimated_bytes,
       CASE WHEN s.fetched_utc IS NULL THEN 'no successful poll'
            WHEN h.fetched_utc IS NOT s.fetched_utc THEN 'archive behind'
            WHEN s.status <> 'fresh' THEN 'stale feed'
            WHEN h.estimated_bytes >= 150000000 THEN 'export soon'
            ELSE 'current' END AS status
FROM (SELECT 1) LEFT JOIN ea_status s ON 1
LEFT JOIN ea_history h ON h.fetched_utc=(SELECT max(fetched_utc) FROM ea_history);

CREATE VIEW IF NOT EXISTS ea_history_snapshots AS
SELECT h.fetched_utc,h.recorded_utc,h.area_count,p.areas
FROM ea_history h JOIN ea_history p ON p.fetched_utc=h.source_utc;

SELECT * FROM ea_archive_health;
