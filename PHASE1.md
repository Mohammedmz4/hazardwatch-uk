# Phase 1 data dictionary and handover

## Historical snapshot

The GitHub refresh runs on the 12th at 04:17 UTC and by manual dispatch. The publisher replaces the compact table in one transaction. The original workbooks and local SQLite database retain the wider source columns. Preserve copies separately for reproducibility. A later source release can change counts.

| Neon table hw_cloud.incidents | Meaning |
|---|---|
| incident_id | LFB identifier stored as text, unique within this provider |
| call_date, local_hour | Local call date and hour in Europe/London |
| call_utc | UTC instant, nullable for invalid or ambiguous clock times |
| incident_group, stop_code, special_service | Source hierarchy with unspecified groups labelled explicitly |
| label, family | Detailed label and broader HazardWatch classification |
| property_category, property_type | Recorded setting and property description |
| borough, ward_code | Source geography, subject to administrative changes |
| rounded_location | Approximate grid point transformed to WGS84 with longitude first, SRID 4326. All cloud records use rounded positions |

The local lfb_analysis view prefers published coordinates for 160,519 rows. Spatial coverage does not imply address accuracy. The source categories include 4,244 hazardous materials incidents and 1,667 spills and leaks outside road traffic collisions. These labels cannot identify a specific substance. No missing days or incidents were invented.

Run in Neon with the publisher role after a refresh.

```sql
SELECT count(*) AS incidents, count(DISTINCT incident_id) AS unique_ids,
       min(call_date), max(call_date), count(rounded_location) AS mapped,
       count(DISTINCT borough) AS borough_labels,
       pg_size_pretty(pg_total_relation_size('hw_cloud.incidents')) AS table_size
FROM hw_cloud.incidents;
```

## Live snapshot

The Cloudflare Worker polls every 15 minutes within 35 km of central London. D1 retains the latest successful response only. The area count can include withdrawn records. This is a research feed. It cannot establish flood safety or provide incident-level history.

| D1 object | Meaning |
|---|---|
| ea_snapshot | One row with id 1, UTC fetch time and JSON array of warning areas |
| ea_status | Fetch time, total returned area count and freshness flag |
| ea_active | Fresh areas with severity levels 1–3, excluding withdrawals |

Run each query in the D1 console.

```sql
SELECT * FROM ea_status;
SELECT * FROM ea_active;
```

An empty status result means no successful write. A stale result means current conditions are unknown. A fresh result with zero areas means the API returned an empty list. Check two timestamps on the restored 15-minute schedule. If updates stall, inspect scheduled invocations, errors and the DB binding before switching collectors.

Keep only one live collector enabled. Stop the old laptop timer and check its runtime state in a normal user terminal.

```bash
systemctl --user disable --now hazardwatch-floods.timer
systemctl --user is-active hazardwatch-floods.timer
```

Expected output is inactive. Airflow remains an integration test and optional pilot. Leave hw_floods paused. See [Cloud handover](CLOUD.md) for rollback.
