# HazardWatch London handover

**Checkpoint · 20 December 2026**

[Public dashboard](https://hazardwatch-london-dashboard.natebrooksmz4.workers.dev) · [GitHub Actions](https://github.com/Mohammedmz4/hazardwatch-uk/actions) · [Architecture](ARCHITECTURE.md) · [Project overview](../README.md)

The system covers London only, including the City of London. Keep the £0 infrastructure target. The laptop can be off for cloud collection, the public dashboard and scheduled GitHub checks. Local MLflow, historical feature exports and manual reviews need the research workspace.

## Start here when returning

1. Open the public dashboard. Confirm the map says **Historical replay** for 1 November 2026. Switch models, search for a borough and open the collector panels. The last deployment log confirms publication. Independent browser verification is still outstanding.
2. Check [the public feeds](https://hazardwatch-london-dashboard.natebrooksmz4.workers.dev/feeds.json). Check the source timestamps in each panel. A recent response time alone does not establish fresh readings.
3. Verify weather first. The schedule was missing and was restored. The first successful set of stored weather readings still needs confirmation. Look for the 33-location model, up to four reporting stations and 33-location forecast. Check for a second observation after the next hourly poll.
4. Review recent Actions runs and artifact expiry. If a challenger exists, save it before the seven-day retention period ends. If the decision remains `WAIT_FOR_DATA`, leave training enabled.

Run these read-only checks from the original workstation. No redeployment is needed for routine monitoring.

```bash
cd ~/Projects/hazardwatch-uk
git status -sb
gh variable get HW_NEON_ENABLED
gh variable get HW_RETRAIN_ENABLED
gh run list --workflow retrain.yml --limit 5
gh run list --workflow release.yml --limit 5
bash deploy/weather-status
bash deploy/environment status
curl -fsS https://hazardwatch-london-dashboard.natebrooksmz4.workers.dev/feeds.json | python -m json.tool
```

## Cloud services

| Service | Schedule in UTC | Last evidence and next check |
|---|---|---|
| `hazardwatch-live-monitor` | Every 15 minutes | Flood archive advanced on consecutive polls. Confirm `ea_archive_health` is current. A fresh empty snapshot is valid. |
| `hazardwatch-environment-monitor` | Minute 23 each hour | Twelve fresh readings observed at the 19:25 check, three each for stage, flow, rainfall and groundwater. |
| `hazardwatch-weather-monitor` | Minute 7 each hour | Trigger confirmed. Forecasts use six-hour cycles. Inspect `wx_health` and `wx_errors` if waiting persists. |
| `hazardwatch-london-dashboard` | On demand | Cloudflare version `a56c6773-ded4-4664-8299-9304cb52c139`. Static replay plus independent collector queries. |
| GitHub release checks | 04:17 on the 5th, 19th and 26th | Compare catalogue and Neon dates. Verify the first scheduled run and any downstream refresh. |
| Phase 1 → Phase 2 | 04:17 on the 12th, or dispatched | Full rebuild, publication and enrichment. Keep GitHub as the sole scheduler while `HW_AIRFLOW_OWNS_HISTORY` is unset or false. |
| Phase 5 challengers | After eligible successful Phase 1 or 2 refreshes on main, or manual dispatch | Enabled at launch. The initial manual eligibility check passed. Verify the first automatic trigger separately. |

### Evidence to preserve

| Milestone | Result |
|---|---|
| [Phase 1 publication](https://github.com/Mohammedmz4/hazardwatch-uk/actions/runs/50511255756) | 420,249 London attendances from 1 November 2023 through 30 October 2026. Missing 31 December 2023, partial final month. |
| [Phase 2 enrichment](https://github.com/Mohammedmz4/hazardwatch-uk/actions/runs/50521732607) | Neon incidents and borough-day coverage both ended on 30 October at the latest check. |
| [Phase 3 analysis](https://github.com/Mohammedmz4/hazardwatch-uk/actions/runs/50628585129) | Six executed notebooks, report and map. [Phase 3 notes](PHASE3_HANDOVER.md). |
| [Phase 4 core backtest](https://github.com/Mohammedmz4/hazardwatch-uk/actions/runs/50652000189) | All 19 aggregate tables matched the local core run within 1e-12. Extended experiment and registration ran locally. |
| [Phase 5 eligibility](https://github.com/Mohammedmz4/hazardwatch-uk/actions/runs/50671083587) | Success, `WAIT_FOR_DATA`, zero new days. Checkpoint 30 October 2026. No new models trained or promoted. |

## When new incidents arrive

Check Neon in the project's SQL editor using this read-only query.

```sql
SELECT count(*) AS attendances, min(call_date) AS first_incident,
       max(call_date) AS last_incident,
       (SELECT max(day) FROM hw_cloud.borough_days) AS last_enrichment
FROM hw_cloud.incidents;
```

- **WAIT_FOR_DATA**. The final source date is discarded because it may be incomplete. The initial eligibility threshold is a source ending on or after **28 November 2026**. Future runs require another 28 eligible days beyond the retained cutoff.
- **WAIT_FOR_COVERAGE**. Check all 33 boroughs and 120 recent complete days. Review Phase 2 if enrichment lags. Never fill unknown days with zeros. The pipeline also needs at least a year of history.
- **CHALLENGERS_ONLY**. Four model bundles were produced. Save the evidence and compare each model with its benchmark. Review bias, count interval coverage, event calibration and borough-level misses before considering promotion. Automatic promotion is disabled.

For a successful training run, replace the example shell variable with its numeric run ID and use a new destination. The review command records metadata in local MLflow and checks file hashes.

```bash
read -r -p "Successful challenger run ID? " RUN_ID
dest="data/phase5/downloads/$RUN_ID"
gh run download "$RUN_ID" --pattern 'challengers-*' --dir "$dest"
manifest=$(find "$dest" -name manifest.json -print -quit)
test -n "$manifest" && data/phase4/python311/bin/python -m hazardwatch.retrain_review "$(dirname "$manifest")"
```

The retraining state artifact is retained for up to 90 days. If it expires, recover the last verified cutoff before resuming. See [model operations](../PHASE5.md) for the registry, monitoring thresholds and review process. The October hazardous materials alert came from a historical fold using gradient boosting. The registered random forest still needs prospective evaluation.

## Data and recovery

Back up the following outside the checkout in private, access-controlled storage. Git alone cannot restore the published research snapshot. Stop local MLflow writes before taking a consistent backup. Verify a restore on a separate copy.

| Files under `data/` | Purpose |
|---|---|
| `raw/`, `hazardwatch.sqlite`, `phase2/`, `phase3/` | Original incident snapshot and analysis. Preserve `phase3/cloud-50628585129/map.html` for the exact boundaries. |
| `phase4/experiments/20261220T152207Z/` and `20261220T155157Z/` in the same parent | Core and extended runs. Keep the extended run's `replay-2026-11-01-holiday-no.csv` and model bundles. |
| `phase4/experiments/mlflow.db` and `phase4/experiments/artifacts/` | Local tracking and model registry. Preserve both together and check artifact paths after moving hosts. |
| `phase5/`, `london/issued-*.csv` if present | Preserve `phase5/performance/historical.csv`, registry manifest, decisions and future issue records. |
| `environment/stations.json`, `environment/archive/`, `environment/hydrology/`, `weather/` | Original gauge selection and local research extracts. Rediscovery can choose different stations. |

The disposable PostGIS restore test does not back up Neon or D1. Check cloud recovery settings and export archives separately. See [operations](../OPERATIONS.md), [flood archive](../CLOUD.md), [weather](../WEATHER.md) and [environment](../ENVIRONMENT.md). Keep `NEON_DATABASE_URL` in Actions secrets or a private local environment. Never put database URLs, tokens, raw addresses or model binaries in commits.

## Commands for maintenance

| Goal | Command from the project root |
|---|---|
| Local replay without cloud access | `bash deploy/london --offline --serve` then open http://127.0.0.1:8765 |
| Test the public build without publishing | `bash deploy/launch check` |
| Publish a reviewed dashboard change | `bash deploy/launch dashboard` |
| Recheck training without changing variables | `gh workflow run retrain.yml --ref main` |
| Pause automatic training | `gh variable set HW_RETRAIN_ENABLED --body false` |
| Restore training and test eligibility | `bash deploy/launch training` |
| Check recent weather forecast batches | `bash deploy/weather-export` |
| Preview environmental inputs locally | `bash deploy/features --preview` |
| Review cached historical samples | `bash deploy/backfill --review` |

If the dashboard breaks, roll back only the dashboard Worker to its last working version. Leave collector triggers and databases intact. If a collector stalls, check its individual Worker logs, database binding and cron before any redeployment. The combined launch command changes training settings and publishes the page. Use the narrower commands above for individual tasks.

## Next research decision

The public replay stays historical until timely incident inputs exist. A prospective issue needs complete data through yesterday before 18:00 London time today. Waiting for a monthly release cannot recover a missed issue. Keep future forecasts recorded before outcomes are known.

The three-date Hydrology sample found six candidate series. Only Sweeps Lane groundwater had complete, quality-screened slots on all three sample days and the same reported measurement method as the live gauge. The flow methods differ, and the rain series have quality gaps. Do not merge these samples into training. Establish timing, quality, station mapping and coverage across a larger period first. Compare any new features on identical dates against the incident-only pipeline.

## Portable copy

Open `data/handover/HazardWatch-London.html` in a browser. It contains this handover, the project overview, the diagram and the main runbooks. External evidence links still need a connection. To rebuild after documentation changes run `.venv/bin/python deploy/handover.py` with Mistune 3 installed. Keep this copy separate from the earlier Phase 3 PDF.
