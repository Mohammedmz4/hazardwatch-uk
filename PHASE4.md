# Phase 4 · Next-day fire demand

Run `.venv/bin/python -m hazardwatch.forecast` from the repository root after local Phase 3 aggregation. The module reads SQLite in read-only mode, checks daily and borough fire totals against the local CSVs and writes predictions.csv, metrics.csv, months.csv and boroughs.csv under data/phase4. Run `.venv/bin/python -m unittest discover -s tests` to check the pipeline.

## Forecast definition

Predict the expected number of LFB Fire attendances per borough on London calendar day D. Simulate an evening forecast on D−1 assuming data through D−2 are available. The monthly source refresh cannot supply that frequency in practice. Historical revisions are not reconstructed. This is a retrospective experiment.

An observed London day includes boroughs with zero fires. The missing 31 December 2023 stays unknown. Training and scoring require a known outcome and 28 complete days ending D−2. An unknown count on D−1 does not invalidate that history. No ERA5 observations enter the forecasts.

Compare D−7, the preceding 28 available calendar days ending D−2 and the expanding borough average through D−2. The pooled Poisson regression uses a log link, borough and weekday indicators, two annual harmonics, the borough 28-day mean and the London-wide mean per borough over seven days ending D−2. The fixed quadratic penalty has unit strength and excludes the intercept.

Fit monthly on an expanding window ending two days before the first target in each month. Refresh input histories daily. Earlier test outcomes can enter subsequent forecasts after that delay. Initial training starts from the November 2023 snapshot. Validation covers November 2024 through October 2025. Testing covers 1 November 2025 through 30 October 2026.

## First run

Mean absolute error measures attendances per borough-day. RMSE gives larger misses more weight. Bias is forecast minus observed.

| Forecast | Validation MAE | Test MAE | Test RMSE | Test bias |
|---|---:|---:|---:|---:|
| Same weekday last week | 1.425 | 1.488 | 2.092 | +0.005 |
| 28-day mean | 1.105 | 1.154 | 1.559 | +0.007 |
| Expanding mean | 1.100 | 1.199 | 1.687 | −0.286 |
| Poisson | 1.068 | 1.121 | 1.517 | −0.019 |

Validation included 12,045 forecasts and testing included 12,012. Poisson improved on the 28-day mean in 29 of 33 boroughs and 10 of 12 test months. The overall MAE reduction was 2.9%. Westminster had the largest deterioration at 0.015 additional absolute error per day. No significance claim is made. Keep this evaluation as a benchmark and reserve newly observed dates for independent confirmation before deployment.

## Multi-hazard extension

The same command also writes flooding_counts, flooding_probability and hazmat_probability subdirectories. Each contains the four CSVs described above. Each target has separate monthly fits and reconciles to local Phase 3 daily and borough totals. Python, pandas and NumPy run on CPU with no external training service. Poisson regression predicts expected counts. Logistic regression predicts at least one attendance in a borough on the next London calendar day. For logistic fits and baselines, histories use binary indicators of event days. Missing days remain unknown. Flooding includes indoor events.

| Target | Metric | Validation model / expanding baseline | Test model / expanding baseline |
|---|---|---:|---:|
| Flooding count | MAE | 0.66245 / 0.66543 | 0.69460 / 0.69854 |
| Flooding event | Brier | 0.21907 / 0.22023 | 0.21666 / 0.21881 |
| Hazardous materials event | Brier | 0.09629 / 0.09608 | 0.10542 / 0.10567 |

Brier score averages squared probability errors. Lower is better within each task. The test average predicted event probabilities were 45.26% for flooding and 10.64% for hazardous materials. Observed frequencies were 47.70% and 12.30%. Retain the expanding frequency benchmark for hazardous materials because logistic regression lost on validation. Assess calibration with chronological validation before using probabilities. These are workload estimates for research only.

## Nested quarterly experiments

The separate experiment pipeline freezes all targets at 30 October 2026. Use Python 3.11 with requirements-phase4.txt. The first local run used the existing Conda environment named ai. No activation or database password is needed for local evaluation. Run these commands at the repository root.

```bash
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 MPLBACKEND=Agg
python -m unittest discover -s tests
python -m hazardwatch.experiments
python -m hazardwatch.phase4_report
```

Local inputs are data/hazardwatch.sqlite, Phase 3 daily and borough CSVs, data/phase2/london_days.csv and the Census population embedded in data/phase3/cloud-50628585129/map.html. The fixed snapshot contains 56,868 fires, 25,294 flooding attendances and 4,244 hazardous-materials attendances. The missing day stays missing. Validation stops if those totals or the completeness rules change.

The manual Phase 4 London backtest workflow uses an alternative input path. It needs main, HW_NEON_ENABLED=true and the existing NEON_DATABASE_URL secret. It reads borough-day aggregates in one read-only transaction. Training and report generation run in subsequent steps without database credentials. Only the review outputs are uploaded for three days. No schedule or deployment is enabled. Check GitHub minutes before dispatch. For a manual local replay of the same CSV path, use `python -m hazardwatch.experiments --input path/to/borough-days.csv`.

### Evaluation procedure

- Each target has its own nested search. The four outer periods begin in November 2025, February 2026, May 2026 and August 2026. The last target is 30 October 2026. Parameters stay fixed within each quarter. Input histories advance daily.
- At each origin, evaluate settings over three earlier 60-day blocks. All 33 boroughs on a date stay together. A model fitting a block beginning on D can see labels through D−2. Inner scoring also ends by the outer origin minus two days. A fifth search on 1 November 2026 selects the research bundle, with no subsequent evaluation.
- Compare standardised Poisson or logistic regression at three regularisation settings, 32-tree Random Forests at two minimum leaf sizes and histogram gradient boosting at three combinations of iterations and leaf counts. Event tasks add a balanced-class logistic fit. Scaling is fitted on each training fold. Boosters have no random early-stopping split. The 8 count and 9 event settings give 510 inner fold fits across four tasks and five origins.
- The selection objective is pooled MAE for counts and Brier score for probabilities. Each family also has a separately scored inner winner. The three naïve baselines stay outside selection. Reported quarterly results and the earlier monthly benchmarks use different refit frequencies. Do not interpret their difference as the isolated effect of tuning.
- Inputs include borough, log resident population, weekday, annual harmonics, public holiday, historical averages, raw counts lagged by 2 and 14 days, trailing 7 and 14-day averages and 28-day standard deviation. Each binary target also uses historical event frequencies. Population and borough identity overlap. The holiday calendar is treated as known. Reporting delays and retrospective revisions need prospective checks. No future weather, flood alerts or post-event records are features.
- A logistic map fitted on inner out-of-fold predictions produces an additional probability candidate. The raw model is the primary evaluation. Counts use the higher empirical 90th percentile of absolute inner errors for approximate intervals. Check realised coverage before using these. Model selection reuses the inner outcomes, so those intervals carry no formal guarantee.
- Grouped permutation sensitivity is measured only on outer predictions and never fed back into tuning. Paired block resampling describes uncertainty in differences from simple baselines. The reviewed year has already informed development. Preserve later data for prospective evaluation.

### Reuse and evidence

Under data/phase4/experiments, each UTC run directory holds the training source, environment metadata, inner trial scores, selected settings, held-out predictions, subgroup metrics, probability bins, feature sensitivities and four joblib bundles. A COMPLETE marker indicates training finished. The report command audits the latest complete run and writes index.html, evaluation.ipynb and paired_differences.csv. Pass a specific run directory to review another run. The source notebook is notebooks/phase4/evaluation.ipynb.

For a historical inference smoke test, use `python -m hazardwatch.replay 2026-11-01 --holiday no`. The date is the first target with a complete assumed D−2 cutoff for the frozen bundles. Outcomes for this date are unavailable. The command refuses stale history and models trained beyond the cutoff. Use only trusted local joblib files. The replay requires the same local data sources and scikit-learn version as training. It does not send alerts.

### Optional extended run

In a separate Python 3.11 environment, install requirements-phase4-extended.txt and run `python -m hazardwatch.experiments --extended`, followed by the report command. The extension adds seeded Optuna searches over XGBoost and LightGBM, sampled permutation SHAP values with a training-only background and local MLflow tracking. It adds 1,440 inner fits. No hosted tracking endpoint is required. A run without --extended never imports these packages. Only claim extended results after successful execution. Use the experiment folder for detailed fold records if MLflow is unavailable.

### Local result · 20261220T152207Z

All 510 inner fold scores were recorded. There were 12,012 outer predictions per task. The serialized research fits chosen for 1 November were Poisson for both counts, balanced logistic regression for flooding events and Random Forest for hazardous-materials events. All four reloaded and produced a 33-borough retrospective replay. The table scores quarterly reselection, not these final refits.

| Task | Best naïve baseline | Quarterly selection | Calibrated |
|---|---:|---:|---:|
| Fire MAE | 1.15441 | 1.12777 | — |
| Flooding MAE | 0.69854 | 0.69515 | — |
| Flooding event Brier | 0.21881 | 0.21705 | 0.21650 |
| Hazardous-materials event Brier | 0.10567 | 0.10562 | 0.10541 |

Only the raw flooding event comparison with the strongest naïve baseline had a paired 95% block interval fully below zero. The count intervals covered 86.96% of fire outcomes and 89.51% of flooding outcomes. On 23 June 2026, the sum of borough flooding forecasts was 22.22 against 163 recorded attendances. Keep the earlier monthly models as benchmarks. Prioritise forecast-time weather inputs and performance on extreme days before operational use. No independent future assessment or cloud run occurred.

## Run and review

From the project root, run `bash deploy/phase4 extended` in a network-connected terminal. It uses ~/miniconda3/envs/ai/bin/python or python3.11 to create a separate environment in data/phase4/python311, installs the extended dependencies and runs tests, tuning, replay, contributions and report generation. Set HW_PYTHON to override the Python 3.11 executable. The script prints the report path and never dispatches a cloud run. Use `bash deploy/phase4 core` for the existing scikit-learn environment. Use `bash deploy/phase4 review data/phase4/experiments/20261220T152207Z` to recheck the first saved run.

The local review now includes exact group Shapley values for all 132 predictions across 4 tasks and 33 boroughs on 1 November 2026. It enumerates 64 coalitions against 128 training rows. The reference mean plus signed contributions reproduces each saved raw forecast. This describes model sensitivity under feature replacement, including combinations that may be rare. The optional SHAP package in extended mode instead samples individual feature effects across the four evaluation quarters.

### Archived forecast input

The original training run has no weather features. To test a complete archive, add `--weather forecasts.csv` to the experiments, replay and contributions module commands. Use one row per borough, London target day and forecast vintage. Required columns are day (YYYY-MM-DD), borough, issued_utc, available_utc, forecast_rain_mm, forecast_max_c and forecast_gust_ms. Use ISO timestamps with Z or +00:00. The availability timestamp must record when the forecast became accessible. The pipeline takes the latest issue available by 18:00 London time on D−1 and rejects missing coverage. Include 1 November 2026 for the replay. Never relabel ERA5 observations as forecasts. No verified archive was available for this experiment.

The Neon check on 20 December 2026 found zero rows after the frozen cutoff. Keep the 1 November replay and its issue assumptions unchanged when later outcomes arrive. Its inputs are historical and its predictions were generated retrospectively. Prospective validation requires recording forecasts before their outcomes become known.

## Cloud verification · 20 December 2026

[GitHub Actions run 50652000189](https://github.com/Mohammedmz4/hazardwatch-uk/actions/runs/50652000189) completed the core backtest in 8m31s. Cloud run 20261220T170135Z and local run 20261220T152207Z used the same frozen snapshot through 30 October 2026. All 19 CSV tables matched within an absolute tolerance of 1e-12. The largest absolute difference was 4.05e-13. All 510 inner trial scores agreed within tolerance. All 20 selections and fold dates matched exactly.

Each task covered 12,012 historical borough-days. Fire and flooding MAE were 1.12777 and 0.69515. Calibrated Brier scores were 0.21650 for flooding and 0.10541 for hazardous materials. The cloud artifact contains aggregate evidence only. This closes core reproducibility. Extended training, model files and individual predictions were not compared across environments. Prospective validation and archived weather remain open.
