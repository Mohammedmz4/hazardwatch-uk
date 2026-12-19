# Running the HazardWatch Airflow pilot

Airflow 3.4.1 uses LocalExecutor, two task slots, a dedicated PostgreSQL metadata service, a DAG processor and a loopback-only API and web UI. The existing PostGIS service stores historical incidents. Only the scheduler receives the application writer password. The worker uses a separate named volume for raw files, SQLite, flood state, summaries and dumps. Its paths are under /opt/hw/data. GitHub machines and the existing laptop collector cannot see that volume.

## Start and verify

Install Docker Engine and Compose v2 with a working daemon. Run from the project root under the same account each time. Review the [Airflow Docker prerequisites](https://airflow.apache.org/docs/apache-airflow/stable/howto/docker-compose/index.html) before starting. Allow at least 4 GiB for Airflow alone, plus headroom for pandas, PostgreSQL and backups. Avoid a full historical run alongside other memory-intensive work on an 8 GiB laptop.

```bash
docker info
docker compose version
bash deploy/airflow start
bash deploy/airflow status
bash deploy/airflow password
```

Start appends missing randomly generated secrets to the ignored .env without replacing existing settings. For a previously initialised PostGIS volume, keep its existing credentials. Secure the file and retain the Fernet key. Sign in at http://localhost:8080 as operator using the generated password. Do not share its output or API server logs. [Simple Auth Manager](https://airflow.apache.org/docs/apache-airflow/stable/core-concepts/auth-manager/simple/index.html) is for trusted local use. Use an authenticated production identity provider, TLS and a secret manager before any shared deployment.

Use bash deploy/airflow check to repeat DAG validation, bash deploy/airflow logs for diagnostics and bash deploy/airflow stop to stop Airflow while leaving the application database intact. Re-run start after code changes. The DAGs and application code are baked into the image. Do not remove persistent volumes. Avoid running a standalone worker refresh and the historical DAG against the same database concurrently.

## Scheduling and handover

All DAGs start paused on first creation. Existing pause states persist. Catch-up is off because the feeds describe current snapshots. Replaying old dates does not reconstruct earlier releases. Tasks retry once after two minutes. Times use Europe/London.

| DAG | Schedule | Checks |
| --- | --- | --- |
| hw_historical | 04:17 on the 12th each month | Extract and clean, classify and map, validate, commit PostGIS |
| hw_floods | Every 15 minutes | Fetch separate EA snapshot, fail if last success exceeds 30 minutes |
| hw_quality | Daily 07:30 | Compare PostGIS with refresh audit, check geometry, 40-day refresh age, 100-day latest call age and flood freshness |
| hw_maintenance | Daily 03:15 | Check 2 GiB free, dump hw schema, read archive back |

1. Keep schedules paused until GitHub's airflow job passes. Its disposable database validates the maintenance DAG. The separate refresh job tests restoration with real LFB data. The pilot does not send external notifications. Check failed tasks and logs in the UI.
2. For an isolated historical trial, leave the DAG paused and run the following on the target host. This writes to that host's PostGIS. Back up an existing database first. A manual test executes the same commands without starting recurring schedules.

```bash
docker compose -f compose.yaml -f compose.airflow.yaml exec -T af-scheduler airflow dags test hw_historical
```

3. When ready to transfer monthly ownership, set the GitHub repository Actions variable HW_AIRFLOW_OWNS_HISTORY to true and unpause hw_historical. The manual GitHub integration run remains available. Changing the variable skips scheduled refresh, while scheduled CI checks still run.
4. The laptop timer currently stores warnings in data/floods.sqlite. Switch readers to the Airflow volume before retiring that collector. Stop the timer with systemctl --user disable --now hazardwatch-floods.timer immediately before unpausing and triggering hw_floods. Verify two consecutive successful runs. If a run fails, pause hw_floods and restore the timer with systemctl --user enable --now hazardwatch-floods.timer.
5. Once both feeds work, unpause hw_quality. Unpause hw_maintenance only after sizing storage and arranging encrypted off-host copies and retention. Dumps accumulate without pruning. The DAG checks archive readability. Full restore testing runs separately in GitHub. Airflow metadata is outside these backups.
6. For rollback, pause Airflow schedules, wait for active runs to finish, restore the local timer and remove the GitHub variable. Laptop sleep interrupts scheduling. Use a continuously running host for ongoing monitoring.
