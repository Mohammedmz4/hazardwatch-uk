# HazardWatch London

[Open the dashboard](https://hazardwatch-london-dashboard.natebrooksmz4.workers.dev) · [Architecture](docs/ARCHITECTURE.md) · [Operations handover](docs/HANDOVER.md) · [Training results](PHASE4.md)

How many fires and floods might London Fire Brigade attend in each borough tomorrow? How likely is at least one flooding or hazardous materials attendance? HazardWatch studies those questions across **33 London boroughs** using 420,249 historical attendances.

The dashboard pairs a **1 November 2026 historical replay** with independently refreshed environmental readings. Select a model, then choose a borough on the map or search the ranked list. A reading describes conditions at a monitoring site. The replay estimates service demand under a historical reporting assumption. Neither provides emergency advice.

![London system architecture showing incident processing, model evaluation, environmental collectors and public dashboard](docs/architecture.svg)

## What the backtest found

The extended experiment used chronological validation, nested hyperparameter selection and quarterly refits. Each task covered **12,012 borough-days** from 1 November 2025 through 30 October 2026. The scores describe the selection process across those periods. The final candidates still need prospective evaluation.

| Next-day target | Historical score | Version 1 candidate |
|---|---:|---|
| Fire attendances | 1.1333 MAE | Poisson regression |
| Flooding attendances | 0.6981 MAE | Poisson regression |
| At least one flooding attendance | 0.2165 Brier | Balanced logistic regression |
| At least one hazardous materials attendance | 0.1055 Brier | Random forest |

Mean absolute error (MAE) is measured in attendances per borough-day. The Brier score measures squared probability error. Lower is better within a task. Both event scores use calibrated probabilities. See the [historical performance review](PHASE5.md) for the October hazardous materials alert and [core backtest](PHASE4.md) for the separate reproducibility experiment.

**Why the map shows a replay.** A next-day issue at 18:00 London time requires incident history through yesterday. The monthly incident release cannot reliably meet that deadline. The last verified snapshot spans 1 November 2023 to 30 October 2026. The missing 31 December 2023 stays unknown. Automatic training can fit new research candidates as releases arrive, but the workflow never promotes them to the public dashboard.

## Run the tests from a clean checkout

Use Python 3.11 on Linux or WSL and Node.js 22.13+ or 24. These checks use fixtures and local databases. They require no cloud credentials.

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-phase4.txt
python -m unittest discover -s tests
node cloud/test.mjs
node cloud/test-weather.mjs
node cloud/test-environment.mjs
node cloud/test-dashboard.mjs
```

For a first data run, follow the [ingestion guide](docs/INGESTION.md). The original model bundles, incident files, MLflow store and deployment credentials stay outside Git. The [handover](docs/HANDOVER.md) lists the files needed to rebuild the published replay on the original machine.

## Explore the project

| Area | Code and evidence |
|---|---|
| Ingestion and validation | [Source contract](PHASE1.md) · [ETL](hazardwatch/etl.py) · [Release checks](.github/workflows/release.yml) |
| Spatial and temporal features | [PostGIS enrichment](PHASE2.md) · [Feature definitions](hazardwatch/features.py) |
| Exploratory analysis | [Six notebooks](notebooks/phase3) · [Findings and limitations](PHASE3.md) |
| Forecasting | [Evaluation design](PHASE4.md) · [Experiments](hazardwatch/experiments.py) · [Forecast replay](hazardwatch/replay.py) |
| Model operations | [MLflow and monitoring](PHASE5.md) · [Retraining workflow](.github/workflows/retrain.yml) |
| Environmental data | [Flood archive](CLOUD.md) · [Weather](WEATHER.md) · [Gauges and backfill](ENVIRONMENT.md) |
| Deployment and recovery | [Cloud dashboard](cloud/dashboard.mjs) · [Operations](OPERATIONS.md) · [Optional Airflow pilot](AIRFLOW.md) |

## Data and responsible use

London Fire Brigade via the London Datastore (OGL v2), Environment Agency (OGL v3), ONS and Ordnance Survey © Crown copyright and database right 2024, Open-Meteo (CC BY 4.0) and NOAA Aviation Weather Center. The phase guides document additional sources, licences and transformations. Keep granular incident data private. London is the project scope. The flood search radius can include neighbouring areas.
