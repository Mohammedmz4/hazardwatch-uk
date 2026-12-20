CREATE VIEW IF NOT EXISTS ea_observations AS
SELECT h.fetched_utc,h.recorded_utc,
       json_extract(j.value,'$.floodAreaID') AS area,
       json_extract(j.value,'$.severityLevel') AS level,
       json_extract(j.value,'$.timeRaised') AS raised,
       json_extract(j.value,'$.description') AS description
FROM ea_history_snapshots h,json_each(h.areas) j;

CREATE VIEW IF NOT EXISTS ea_gaps AS
WITH polls AS (
 SELECT lag(fetched_utc) OVER (ORDER BY fetched_utc) AS previous_utc,fetched_utc
 FROM ea_history
)
SELECT previous_utc,fetched_utc,
       round((julianday(fetched_utc)-julianday(previous_utc))*1440,1) AS minutes_between
FROM polls WHERE round((julianday(fetched_utc)-julianday(previous_utc))*86400)>1200;

CREATE VIEW IF NOT EXISTS ea_alert_intervals AS
WITH polls AS (
 SELECT fetched_utc,lag(fetched_utc) OVER (ORDER BY fetched_utc) AS prev_poll,
        lead(fetched_utc) OVER (ORDER BY fetched_utc) AS next_poll
 FROM ea_history
), ordered AS (
 SELECT o.*,p.prev_poll,p.next_poll,
        lag(o.fetched_utc) OVER w AS prev_seen,lag(o.level) OVER w AS prev_level,
        lead(o.fetched_utc) OVER w AS next_seen,lead(o.level) OVER w AS next_level
 FROM ea_observations o JOIN polls p USING(fetched_utc)
 WINDOW w AS (PARTITION BY o.area ORDER BY o.fetched_utc)
), runs AS (
 SELECT *,sum(CASE WHEN prev_seen=prev_poll AND prev_level=level
                   AND round((julianday(fetched_utc)-julianday(prev_seen))*86400)<=1200
                   THEN 0 ELSE 1 END) OVER (PARTITION BY area ORDER BY fetched_utc) AS segment
 FROM ordered
), spans AS (
 SELECT area,segment,level,min(fetched_utc) AS first_seen,max(fetched_utc) AS last_seen,
        count(*) AS observations FROM runs WHERE level BETWEEN 1 AND 3
 GROUP BY area,segment,level
)
SELECT s.area,s.level,r.description,s.first_seen,s.last_seen,s.observations,
       round((julianday(s.last_seen)-julianday(s.first_seen))*1440,1) AS observed_minutes,
       CASE WHEN r.next_poll IS NULL THEN 'last observation'
            WHEN round((julianday(r.next_poll)-julianday(s.last_seen))*86400)>1200 THEN 'gap'
            WHEN r.next_seen IS NOT r.next_poll THEN 'absent'
            WHEN r.next_level=4 THEN 'withdrawn'
            ELSE 'severity change' END AS end_reason,
       CASE WHEN r.next_seen=r.next_poll
                 AND round((julianday(r.next_poll)-julianday(s.last_seen))*86400)<=1200
            THEN r.next_level END AS following_level
FROM spans s JOIN runs r ON r.area=s.area AND r.fetched_utc=s.last_seen;
