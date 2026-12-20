SELECT * FROM wx_health;
SELECT * FROM wx_errors ORDER BY id DESC LIMIT 5;
SELECT * FROM wx_stations WHERE slot_utc=(SELECT max(slot_utc) FROM wx_batches WHERE kind='station');
SELECT * FROM wx_hourly WHERE slot_utc=(SELECT max(slot_utc) FROM wx_batches WHERE kind='model') LIMIT 5;
SELECT day,count(DISTINCT borough) AS boroughs FROM wx_forecasts
WHERE slot_utc=(SELECT max(slot_utc) FROM wx_batches WHERE kind='forecast') GROUP BY day ORDER BY day;
