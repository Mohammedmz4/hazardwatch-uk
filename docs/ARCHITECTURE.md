# London system architecture

[Project overview](../README.md) · [Handover and troubleshooting](HANDOVER.md)

![The three data paths and their deployment boundaries](architecture.svg)

## Where the numbers come from

| Data product | Storage | Update mechanism | Consumer |
|---|---|---|---|
| Validated LFB attendance history | Neon schema `hw_cloud` | GitHub Actions and London Datastore releases | Analysis, historical modelling and challenger checks |
| Historical replay and evaluation | Local Phase 3–5 artifacts, then a static HTML asset | Explicit dashboard build | Public map, borough list and performance cards |
| Flood alerts | D1 `hazardwatch-floods` | Cloudflare scheduled Worker | Current alert table and archived observations |
| Forecasts and weather | D1 `hazardwatch-weather` | Cloudflare scheduled Worker | Collector health and local feature exports |
| River, rainfall and groundwater readings | D1 `hazardwatch-environment` | Cloudflare scheduled Worker | Latest gauge values and local feature exports |

### 1. London incident history

The [release check](../hazardwatch/release.py) compares catalogue month, last incident date and last enriched borough day. A new month requests Phase 1. Lagging enrichment can trigger Phase 2 separately. The full monthly refresh can capture corrections within a month that the lightweight checks miss.

[Phase 1](../.github/workflows/phase1.yml) rebuilds the rolling 36-month snapshot, validates classifications and dates, exercises PostGIS and verifies a backup restore in a disposable database. The [publisher](../hazardwatch/cloud.py) rejects a regressing end date and writes a compact, rounded-location subset in a transaction. [Phase 2](../hazardwatch/enrich.py) adds calendar, population, geography and weather context. These are separate operations. A failed enrichment can leave the two dates out of sync. The training export checks incident totals against borough totals before proceeding.

### 2. Historical research and candidate training

The [experiments](../hazardwatch/experiments.py) use chronological outer evaluations with hyperparameter selection inside the training period. The two count tasks estimate attendances. The event tasks predict at least one attendance. The [registry](../hazardwatch/registry.py) tracks the November refits locally in MLflow. The retrospective test scores belong to the sequence of earlier fits.

[GitHub retraining](../.github/workflows/retrain.yml) reads aggregates in a credentialed export step. It then checks coverage, evaluates the existing model configurations against simple benchmarks and, if eligible, produces four refits. It stores the decision and optional candidate files as workflow artifacts. It does not run another tuning search, change MLflow aliases or replace public predictions.

For target date D, the issue deadline is 18:00 Europe/London on D−1. The most recent required complete incident date is D−2. Historical evaluation assumes that reporting delay. Operational issuance requires data that actually arrived in time. A delayed monthly release can support retraining long after the opportunity to issue a next-day forecast has passed.

### 3. Public dashboard and live collectors

The [public builder](../hazardwatch/public_dashboard.py) selects 33 boundary paths, the four estimates per borough and summary fields from the frozen experiment. [The launch script](../deploy/launch) stages the static asset and headers in a temporary directory. The public endpoint has no Neon connection, model artifacts or raw incident export.

The browser fetches `GET /feeds.json` on load and every five minutes. The [dashboard Worker](../cloud/dashboard.mjs) runs three fixed D1 queries. An unavailable feed returns null independently of the others. Empty arrays mean the query succeeded with no rows. Check source timestamps separately from the response timestamp. The Worker caches successful responses for up to 240 seconds and partial failures for 30 seconds. Private diagnostic errors stay off the public response.

The [local dashboard](../hazardwatch/london.py) runs on loopback and can inspect local prospective records. It is independent of the public Worker. Stopping the local server leaves collection, GitHub workflows and public hosting running.

## Historical and live features

- [Forecast weather](../hazardwatch/forecast_weather.py) selects the most recent forecast available by the issue deadline. Reanalysis and subsequent observations cannot substitute for archived forecast versions.
- [Gauge features](../hazardwatch/environment_features.py) filter observations and revisions by availability before selecting values. Missing rainfall intervals stay missing. Gauge station units, datums and timestamps are retained.
- [Hydrology review](../hazardwatch/hydro_review.py) reports historical quality and sampling gaps. Raw daily dumps may contain late corrections. Matching a station name or comparing equal clock readings does not establish historical availability.
- The four registered candidates use incident history, calendar and population. Environmental features remain separate until a documented station-to-borough approach and a time-valid comparison justify a change.

## Deployment boundaries

The project targets £0 running cost. Check remaining GitHub Actions minutes, artifact retention, Cloudflare usage and Neon quotas before increasing frequency. Keep raw records, MLflow files, secrets and generated deployment state outside Git. Airflow is an optional local pilot. Do not schedule the same historical refresh from both Airflow and GitHub.
