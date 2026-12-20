# Free-plan cloud setup

No AWS resources or local Docker installation required. Keep all providers on Free. Check GitHub billing first. Set a zero paid-usage budget for Actions with stop usage enabled, including any applicable storage budget. Check existing large artefacts. Usage by other projects shares allowances. Exceeding a free quota may stop updates. No guaranteed uptime.

## 1. Verify the pipeline first

Push main and manually dispatch Phase 1. Leave HW_NEON_ENABLED unset. In the refresh job read the compact PostGIS export step for the indexed size. It uses temporary PostGIS, separate from the large full-record integration table. A failed check stops publication. Never connect the full-record integration loader directly to a free database.

## 2. Historical database

1. Create a dedicated [Neon Free](https://neon.com/pricing) project, preferably London if available. Use the smallest compute and keep automatic suspension enabled. Verify the displayed free quotas before use.
2. In SQL Editor on the default database run [cloud/neon.sql](cloud/neon.sql) once. Set or reset the password of hw_publisher in the console. Choose that role and the same database under Connect. Turn pooling off. Copy the direct PostgreSQL URI privately.
3. In the private GitHub repository under Settings → Secrets and variables → Actions add the repository secret NEON_DATABASE_URL. Never paste it into chat, a tracked file or a command line. Create the repository variable HW_NEON_ENABLED with value true. Only enable the variable after the dry run passes. Restrict writes to main to trusted contributors.
4. Dispatch Phase 1 on main. A successful refresh publishes the same compact snapshot monthly unless HW_AIRFLOW_OWNS_HISTORY is set to true. Verify as hw_publisher with the SQL below. Disable publication by removing HW_NEON_ENABLED.

```sql
SELECT count(*),min(call_date),max(call_date),
       pg_size_pretty(pg_total_relation_size('hw_cloud.incidents'))
FROM hw_cloud.incidents;
```

The table contains one row per attendance with dates, classification, property type, borough, ward and rounded-grid point. Raw address fields and original high-precision coordinates stay out. Treat the table as private. The complete source stays in the original workbooks and existing SQLite snapshot. The full cloud integration database is temporary. Rebuilds replace the compact table contents in a transaction. Check provider usage separately because branches, temporary files, WAL and history are outside the relation-size check. A dedicated database and project are assumed. The 350 MB table limit and 450 MB database preflight are conservative engineering thresholds, not billing controls.

## 3. Flood warnings

1. On Cloudflare Workers Free create a D1 database called hazardwatch-floods. Run the statements from [cloud/d1.sql](cloud/d1.sql) in its console.
2. Create a JavaScript Worker and replace the starter code with [cloud/floods.mjs](cloud/floods.mjs). Bind that D1 database to the Worker with the variable name DB. Deploy and disable public routes. The fetch handler only returns 404.
3. Add a Cron Trigger with expression `*/15 * * * *`. Check Worker logs and D1 with `SELECT * FROM ea_status;` and `SELECT * FROM ea_active;`. No status row means no successful collection. A fresh zero count is valid. An expired snapshot is unknown. Inspect free CPU usage and errors during active warnings.
4. After two successful scheduled updates, stop the laptop collector in your connected terminal with `systemctl --user disable --now hazardwatch-floods.timer`. Keep the Airflow flood schedule paused. If reverting, remove the Cloudflare trigger before restoring the laptop timer.

The original Cloudflare schema retains one current snapshot. Apply the archive migration below for history. It does not wake Neon every 15 minutes. The locations cover a 35 km radius around central London. This uses Environment Agency flood and river level data from the real-time data API (Beta). The feed is for analysis only. It is independent of emergency attendance records.

### Archive successful D1 polls

For the existing hazardwatch-floods database, leave the Worker, DB binding and 15-minute schedule in place. Apply [archive.sql](cloud/archive.sql) in the D1 console. The two triggers run on the existing snapshot insert and on newer updates. The migration seeds the current snapshot if history is empty. An empty source starts archiving at the next successful poll. It cannot restore overwritten snapshots. Repeating the migration does not duplicate existing polls.

Run [archive-check.sql](cloud/archive-check.sql). Expect both trigger names, matching live and archive timestamps and a current health status once collection is fresh. Check again after the next scheduled poll. Confirm the timestamps advance and earlier rows remain. The existing ea_active and ea_status queries continue to work. If the dashboard splits a trigger, execute each entire CREATE TRIGGER statement including its final END as a unit. Alternatively use an authenticated Cloudflare CLI from the project root:

```bash
npx wrangler d1 execute hazardwatch-floods --remote --file cloud/archive.sql
npx wrangler d1 execute hazardwatch-floods --remote --file cloud/archive-check.sql
```

For historical analysis apply [archive-analysis.sql](cloud/archive-analysis.sql) after the base migration. This adds views only. Example queries for small archives:

```sql
SELECT * FROM ea_gaps ORDER BY fetched_utc DESC LIMIT 10;
SELECT * FROM ea_alert_intervals ORDER BY first_seen DESC LIMIT 20;
SELECT * FROM ea_observations WHERE fetched_utc >= strftime('%Y-%m-%dT%H:%M:%fZ','now','-1 day');
```

Each ea_history row records a successful poll. Matching consecutive JSON arrays share one payload through source_utc. Read ea_history_snapshots to reconstruct the arrays. An empty array means no areas returned. A missing poll means unknown conditions. Check Worker logs for failed requests. The gap view flags spacing over 20 minutes. It cannot identify the cause. The health view uses the original 30-minute freshness rule. The archive stores the Worker's collection start as fetched_utc and D1 insertion time as recorded_utc. Use the latter for conservative availability checks. The seed may have been collected earlier.

Intervals measure time between first and last observations of the same severity. A single observation contributes zero observed minutes. A gap, disappearance, explicit level 4 withdrawal or severity change ends an interval. Last observation does not imply an ongoing alert. These area records cannot serve as confirmed incident labels. Keep the Environment Agency source attribution with exports.

The archive adds one table row per successful poll, about 96 per day at the configured cadence. Check actual D1 usage and account quotas. The archive estimate adds 512 bytes per poll plus new JSON payload bytes. It excludes other tables, indexes and database overhead. Export and verify a backup well before the 150 MB advisory. An insert is skipped if the estimated total plus the incoming full payload and allowance reaches 200 MB. This is a precaution, not a database quota guarantee. No automatic deletion occurs. The live snapshot can continue when this check skips an insert. For a large history, analyse exports locally because interval queries can scan and expand the entire archive.

If an archive trigger errors, its transaction can block a snapshot update. Apply [archive-pause.sql](cloud/archive-pause.sql) to remove only these triggers and verify that ea_status advances. The history and original live views remain intact. Reapply archive.sql to resume after resolving the cause. Do not delete referenced history rows.

## Limits and delivery

GitHub runs CI and monthly ETL. Airflow runs integration checks on disposable infrastructure. There is no permanent scheduler UI. To conserve artefact storage, the pipeline delivers source for three days and aggregate CSVs for seven days. Rebuild Docker images from the matching commit. The live deployment is a separate Cloudflare Worker, managed in its dashboard. No paid services, automatic plan upgrades or public dashboards are configured by this repository.
