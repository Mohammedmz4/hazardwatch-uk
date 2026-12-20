# HazardWatch UK operations

## Delivery boundary

The worker is a batch process. A push or pull request tests the code and container. Dispatch Phase 1 on GitHub after pushing to run the integration job. A monthly check runs on the 12th at 04:17 UTC (04:17 GMT or 05:17 BST). This is a chosen poll time, with no guarantee of a new LFB release. Check GitHub Actions usage and failure notifications. Runs can be delayed. The job rebuilds a separate ephemeral database, checks row counts and spatial validity and restores a dump to a second database. Successful runs retain aggregate results for seven days. Worker images are rebuilt from source. On main with HW_NEON_ENABLED set to true, a successful refresh also writes the compact table to Neon. The full integration database is discarded. Cloudflare schedules its Worker independently. The backup recovery test covers the disposable PostGIS schema only. It does not establish recoverability of Neon or D1.

## Persistent installation on a Linux host with Docker Compose v2

Use a dedicated host with sufficient RAM for both Excel files and disk for the staging files, database and backups. Run commands from the repository root. Initialise secrets once, then store them securely outside Git. The database role is created on first volume initialisation. Changing the file later does not rotate existing database passwords.

```bash
(umask 077; set -C; printf 'HW_ADMIN_PASSWORD=%s\nHW_WRITER_PASSWORD=%s\n' "$(openssl rand -hex 32)" "$(openssl rand -hex 32)" > .env)
docker compose build worker
docker compose up -d --wait db
docker compose run --rm worker refresh
docker compose exec db psql -U postgres -d hazardwatch -c 'SELECT * FROM hw.refreshes ORDER BY finished_at DESC LIMIT 1'
```

Use the same Git revision as the successful integration run when building. Pin trusted image digests and dependency hashes before deploying to a shared environment.

PostgreSQL has no published port. Access it using docker compose exec. The writer owns the hw schema and cannot administer the cluster. Protect host and Docker access because runtime credentials are visible to administrators. Compose uses its own volumes, separate from the laptop databases. Never run compose down with -v on a persistent host. Run one refresh at a time per working volume. Cloud deployment, host scheduling, remote storage and on-call notifications require a chosen destination.

## Validation and monitoring

Run python -m hazardwatch.quality against the local SQLite snapshot after analysis. Review data/results/analysis/quality.json for the latest day, partial final month, known gap, rounded coordinates and unresolved times. The 31 December 2023 exception was verified directly against both workbooks. No imputation is performed. Unexpected missing days, invalid map coverage, unmapped Special Service types, rejects, broken joins, future dates or the wrong number of months block delivery. A previously valid but stale extract can pass. Compare the latest call date against the catalogue on each run.

The PostGIS writer checks the SQLite snapshot again and rejects a regression in the maximum date. It streams records into a temporary table before replacing hw.incidents in a transaction. The previous PostGIS snapshot survives transaction failures. The SQLite working copy may be partially refreshed after a failed run. Correct the cause before retrying. Query hw.refreshes for successful commits. The local reports and flood collector remain separate. For flood monitoring check ea_sync age and journalctl --user -u hazardwatch-floods.service. Empty results with a stale sync are unknown.

## Backup and recovery

Run python -m hazardwatch.backup for consistent integrity-checked local SQLite copies under data/backups. To opt into a daily 03:15 Europe/London backup on the existing laptop, install the two deploy/hazardwatch-backup.* files into ~/.config/systemd/user, reload the user daemon and enable hazardwatch-backup.timer. Keep the host active or use the persistent timer's catch-up behaviour. No files are automatically pruned. Plan retention before enabling the timer, allowing roughly 264 MiB per historical copy. Open a backup separately and compare counts before restoring. Stop writers and preserve the existing database and journal files before switching paths.

Run sh deploy/pg-backup.sh before refreshing persistent PostGIS. This saves the hw schema and its data. It excludes roles, other schemas and SQLite. Copy backups to access-controlled encrypted off-host storage and test recovery. To restore into a fresh database in the same cluster with hw_writer present, replace DUMP_PATH with the selected file.

```bash
docker compose exec -T db createdb -U postgres recovery
docker compose exec -T db psql -U postgres -d recovery -c 'CREATE EXTENSION IF NOT EXISTS postgis'
docker compose exec -T db pg_restore --exit-on-error -U postgres -d recovery < DUMP_PATH
docker compose exec -T db psql -U postgres -d recovery -c 'SELECT count(*),max(call_date) FROM hw.incidents'
```

Verify the result against the quality report before switching consumers. A local backup alone cannot recover a lost disk.

## London release checks

Keep the full Phase 1 run on the 12th to pick up corrections within a month. The Check London incident release workflow also checks the London Datastore catalogue at 04:17 UTC on the 5th, 19th and 26th. It can be dispatched manually on main. It uses the existing NEON_DATABASE_URL secret, requires HW_NEON_ENABLED=true and skips when HW_AIRFLOW_OWNS_HISTORY=true.

A later catalogue month triggers Phase 1, including its existing validation, publication and enrichment steps. If the incident month is current and the last borough day differs, only Phase 2 is requested. Otherwise the check stops. Missing month metadata or a regressing catalogue fails the check. The dispatch job alone requests Actions write access. A successful dispatch means GitHub accepted the request. Check the downstream run separately for completion. A new catalogue month does not guarantee that yesterday's incidents are available.
