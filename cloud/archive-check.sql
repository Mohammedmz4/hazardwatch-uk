SELECT * FROM ea_archive_health;
SELECT fetched_utc,recorded_utc,area_count,source_utc,estimated_bytes
FROM ea_history ORDER BY fetched_utc DESC LIMIT 5;
SELECT name FROM sqlite_schema WHERE type='trigger' AND name IN ('ea_history_insert','ea_history_update');
