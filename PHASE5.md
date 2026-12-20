# Phase 5 · Local model registry

Four MLflow research candidates come from the extended experiment 20261220T155157Z. Each version links to the original finished run and its metrics, trial scores and SHAP files. The model signature takes the 55 engineered features in hazardwatch.experiments. Do not pass raw incident records.

| Registered name | Version | Model | Outputs |
|---|---:|---|---|
| hazardwatch-london-fire-count | 1 | Poisson | Expected count, lower and upper bounds |
| hazardwatch-london-flood-count | 1 | Poisson | Expected count, lower and upper bounds |
| hazardwatch-london-flood-event | 1 | Balanced logistic | Raw and calibrated probability |
| hazardwatch-london-hazmat-event | 1 | Random Forest | Raw and calibrated probability |

Use the Phase 4 Python environment from the repository root. The UI binds to the laptop only.

```bash
data/phase4/python311/bin/mlflow ui --backend-store-uri "sqlite:///$PWD/data/phase4/experiments/mlflow.db" --host 127.0.0.1 --port 5000
```

Open http://127.0.0.1:5000 and select Models. Use the candidate alias to inspect a research model, or pin a numeric version for reproducible analysis. There is no production champion.

## Verification and recovery

Run `data/phase4/python311/bin/python -m hazardwatch.registry` to repeat the initial registration check against the trusted local Phase 4 files. It checks bundle hashes, records the training cutoff, software versions and source hashes, packages preprocessing and postprocessing for engineered inputs, and reloads models through their version and candidate alias. It checks expected counts, interval bounds and both probability outputs against the 1 November 2026 replay. This verifies serialization. No outcome for that date is used.

The bootstrap targets the frozen run only. Repeating it unchanged reuses each version. A changed package has a new identity. Existing aliases stay in place. Do not load untrusted model files. The manifest is data/phase5/registry.json. The first run saved a database-only snapshot at data/phase5/pre-registry.sqlite. For a full backup retain the SQLite database and data/phase4/experiments/artifacts together. Artifact locations refer to the local filesystem.

Before considering promotion, compare candidate and benchmark on the same new dates, check calibration and large misses, and verify that every feature is available by forecast time. The original training cutoff is 30 October 2026. Weather inputs were disabled. GitHub checks retraining eligibility after eligible refreshes. The public dashboard serves a frozen replay. Model promotion remains manual.

## 5.3 · Champion–challenger review

Run `data/phase4/python311/bin/python -m hazardwatch.challenge` to compare the core and extended quarterly training procedures. In MLflow open Experiments → hazardwatch-comparisons. The local summary is data/phase5/comparisons/historical.csv. Each decision records the input hashes, evaluation period, scores, bias, paired loss interval, monthly and borough results, and probability calibration where applicable. Identical inputs under the same policy reuse the finished MLflow run.

There is no champion yet. The historical reference is core run 20261220T152207Z. The challenger is extended run 20261220T155157Z. Both use the same 12,012 borough-days per task from 1 November 2025 to 30 October 2026. Their quarterly fits precede the registered November refits. Historical comparisons always return HOLD.

| Task | Reference | Challenger | Months improved | Boroughs improved |
|---|---:|---:|---:|---:|
| Fire MAE | 1.127766 | 1.133266 | 5/12 | 5/33 |
| Flooding MAE | 0.695145 | 0.698123 | 3/12 | 9/33 |
| Calibrated flood Brier | 0.216498 | 0.216489 | 9/12 | 16/33 |
| Calibrated hazmat Brier | 0.105411 | 0.105467 | 4/12 | 13/33 |

Lower scores are better. Flood probability calibration error increased from 0.010715 to 0.013272. Keep the reference methods for comparison and retain all four research candidates.

### Future registered versions

When two distinct versions exist, supply a task, two numeric versions and their archived forecast CSVs in reference then challenger order. For example, after registering version 2 and collecting outcomes:

```bash
data/phase4/python311/bin/python -m hazardwatch.challenge \
  --task fire_count --versions 1 2 --files reference.csv challenger.csv
```

Use day (YYYY-MM-DD), borough, actual, prediction, model_uri and recorded_utc. Supply expected counts or calibrated event probabilities. Use a numeric URI such as models:/hazardwatch-london-fire-count/1. Recording times must explicitly use UTC, follow registration and be no later than 18:00 London time on D−1. Both files must cover the same consecutive days and boroughs with identical outcomes. Preserve trusted issue-time records separately because timestamps in CSV files alone cannot prove prospective collection.

Policy paired-v1 uses provisional review thresholds chosen for this project. Require 90 consecutive days, a strictly negative upper bound on the paired 95% loss difference interval, wins in a majority of months and boroughs, and no increase in expected calibration error for probabilities. The interval uses 2,000 circular resamples of 14-day blocks preserving entire London days. Calibration uses ten equal-width probability bins weighted by their observation counts. A pass means REVIEW for a human decision. The evaluator never promotes, deletes or reassigns a registered version.

## 5.4 · Feature drift

Run `data/phase4/python311/bin/python -m hazardwatch.drift` to replay the historical check. In MLflow open hazardwatch-drift and select runs with parameter policy equal to seasonal-v2. This revision includes equality at the review threshold so that a maximum KS distance of one can trigger review. Earlier seasonal-v1 runs remain available for audit.

The historical window covers 3–30 October 2026. Its reference is 4–31 October 2025, exactly 52 weeks earlier to match weekdays. All four tasks were CLEAR. This exercise used the training snapshot and cannot establish current drift or forecast quality.

For incoming features, supply a task and a CSV of model inputs recorded at forecast time.

```bash
data/phase4/python311/bin/python -m hazardwatch.drift --task fire_count --input features.csv
```

Use day (YYYY-MM-DD), borough and all 55 named v1 features for 28 consecutive post-training days across 33 boroughs. Omit labels and identifiers. Each window needs a complete matching reference in the frozen history. Incomplete windows, invalid rates or nonfinite inputs, geography changes and inconsistent date encodings stop evaluation. Check the source if validation fails. No live feed or schedule is enabled.

The nine history features are compared using the two-sample Kolmogorov–Smirnov distance and Wasserstein distance. London-wide weekly history contributes once per day. The provisional review threshold for each KS distance is the larger of 0.10 and the 95th percentile across preceding 28-day comparisons with complete reference data. The replay used 22 such comparisons. These are descriptive thresholds with limited seasonal history. They carry no formal significance guarantee. Any threshold hit requests review. No alias changes, alerts or retraining occur automatically.

See data/phase5/drift/historical.csv for the summary. Each task's MLflow artifacts include feature means and distances, threshold calibration history and per-borough mean changes. Repeating a completed check with identical inputs and policy reuses its tracking run.

## 5.5 · Performance monitoring

Use `data/phase4/python311/bin/python -m hazardwatch.performance` for the extended historical replay. Inspect hazardwatch-performance in MLflow or data/phase5/performance/historical.csv. Artifacts contain daily loss, rolling 28-day loss, prior 84-day loss, borough scores, completeness, 28-day reviews and reliability bins for event tasks. These historical predictions came from quarterly backtests. They do not measure the November registry refits.

For prospective monitoring provide separate archived forecasts and outcomes for one task at a time. Example for fire counts:

```bash
data/phase4/python311/bin/python -m hazardwatch.performance \
  --task fire_count --version 1 --forecasts forecasts.csv --outcomes outcomes.csv
```

The forecast CSV needs day, borough, model_uri, recorded_utc and prediction. Count tasks also need lower and upper. Use numeric model versions, UTC recording timestamps, expected counts or calibrated event probabilities, and the same timing rules as 5.3. Supply every borough on every forecast day. The outcomes CSV needs day, borough and actual. Use non-negative integer counts or 0/1 event indicators. Only include final outcomes from completed days. Blank or absent values leave the whole date pending. A zero is scored. The monitor checks dates and registry metadata but relies on the authenticity of the input archives.

Policy performance-v1 reviews 28-day blocks ending on the last complete date. It flags MAE or Brier loss more than 10% above the preceding 84-day average, expected calibration error above 0.05, or empirical count interval coverage below 85% against the nominal 90% target. These provisional thresholds are diagnostic. Missing dates break rolling comparisons. WARMUP indicates insufficient prior history, PENDING indicates no complete recent window. Check scored_through and pending_days because the most recent scored date may lag the archive. A review never initiates retraining or promotion.

### Historical findings

Each task covered 364 days and 12,012 borough-day predictions. The last scored window was 3–30 October 2026.

| Task | Latest loss | Prior loss | Latest status | Reviews across 13 windows |
|---|---:|---:|---|---:|
| Fire MAE | 0.9740 | 1.4569 | CLEAR | 6 |
| Flood MAE | 0.7304 | 0.6721 | CLEAR | 3 |
| Flood event Brier | 0.2144 | 0.2136 | CLEAR | 3 |
| Hazardous materials Brier | 0.1142 | 0.0889 | REVIEW | 2 |

The last two hazardous-materials windows triggered review. The event rate rose from 9.96% in the preceding 84 days to 13.42% in the last 28. The expanding-frequency benchmark also worsened from 0.08841 to 0.11422. Investigate changes in workload before attributing the increase to the model. No outcomes later than October 2026 were available during this review.

## 5.6 · Challenger retraining

The Phase 5 challenger retraining workflow is manual on main with HW_NEON_ENABLED=true. Setting the repository variable HW_RETRAIN_ENABLED=true also enables a check after successful scheduled or manually dispatched Phase 1 or Phase 2 enrichment workflows on main in the same repository. Push and pull request checks do not train challengers. Check the account's remaining GitHub Actions minutes and storage budget before enabling the automatic trigger. Leave the variable unset or false to disable automatic checks.

Run `gh workflow run retrain.yml --ref main` after publishing the workflow. The export step alone receives the Neon credential. It reads the current rolling history in a read-only transaction, checks borough-day totals against incidents and exports counts, populations and holidays to runner temporary storage. The subsequent model step runs without that credential. The frozen Phase 4 experiment retains its original date filters.

The initial cutoff is 30 October 2026. Exclude the final source date as potentially partial. Require 28 newer days through the retained cutoff, at least one year of history, all 33 known boroughs and 120 complete recent days. Thus the first eligible source must extend through at least 28 November 2026. Revised historical data alone does not trigger fitting. WAIT_FOR_DATA and WAIT_FOR_COVERAGE preserve the previous cutoff.

Use the v1 statistical settings and forest configuration without a new parameter search. For the last 28 days, train an evaluation fit ending two days before the first target. Each fit uses 60 preceding training days for out-of-sample logistic calibration or absolute-error interval estimation with its own two-day reporting delay. Compare expected counts or calibrated probabilities with the Phase 4 simple benchmarks. Refit through the retained cutoff, then reload each saved bundle and verify predictions. The holdout metrics belong to the evaluation fit. The refits require separate future evaluation. The process never sets a registry alias or deploys a model.

The workflow uploads four challenger bundles plus metrics, checksums and a manifest for seven days when training succeeds. Download the archive promptly and preserve it locally. A separate retrain-state artifact carries the effective cutoff in its name for 90 days. A subsequent run reads the last successful main workflow's checkpoint. If unavailable, inspect the previous evidence and restore the verified cutoff before resuming. GitHub artifact retention may be shorter under account policy. Local runs use a file lock, an atomic completed directory and a cutoff file under data/phase5/retraining. A failed fit leaves no new completed bundle or advanced cutoff.

### Local checks and results

```bash
py=data/phase4/python311/bin/python
"$py" -m hazardwatch.retrain --frozen-check
"$py" -m hazardwatch.retrain_review data/phase5/retraining/historical-rehearsal/2026-10-29
```

The frozen check uses a separate state directory. For a refreshed CSV from the export step use `python -m hazardwatch.retrain --input current.csv` in the extended environment. To import a downloaded result, pass the extracted directory containing COMPLETE, metrics.csv, manifest.json and the four bundles to hazardwatch.retrain_review. It checks evidence consistency and hashes, records metrics and metadata under hazardwatch-retraining in local MLflow and does not deserialize or register downloaded models. Only use trusted archives. The hosted runner cannot access the laptop's tracking database.

On 20 December 2026 Neon still ended on 30 October 2026. The normal check correctly waited for data. An isolated historical rehearsal used an earlier checkpoint of 1 October, evaluated 924 borough-days per task from 2–29 October and refitted through 29 October. A second pass skipped the unchanged snapshot. MLflow run f126c2b3dff14a2ebffb5bd335193146 is historical evidence only. [GitHub run 50671083587](https://github.com/Mohammedmz4/hazardwatch-uk/actions/runs/50671083587) succeeded on 20 December 2026. It found zero new days and returned `WAIT_FOR_DATA`. The retained checkpoint is 30 October 2026. No new bundles were produced.

## London research dashboard

Run `bash deploy/london --serve` from the project root. Open http://127.0.0.1:8765 or the generated file `data/london/index.html`. Only the dashboard is served. While the server runs, it checks the three D1 collectors every five minutes. Open tabs check the server cache every 30 seconds and preserve selections. Direct HTML files are static. The refresh only updates collector context. It never issues predictions, queries Neon or retrains a model. Restart the command to update the model snapshot.

Pick a model and select a borough on the map or ranked list. Keyboard users can tab through boroughs and press Enter or Space. The map uses the Phase 3 ONS May 2024 boundaries. The colour scale spans the selected forecast's lowest to highest estimate. Search dims unmatched areas. Run `data/environment/cli/bin/node deploy/test-london.mjs` after building the page for a simulated UI test.

Use `--offline` to skip Cloudflare. The connected snapshot uses the cached Wrangler installation and current login for read-only D1 queries. Collector context stays separate from the models.

The November 2026 replay and historical metrics require the local extended run and Phase 5 performance artifacts. The four candidates remain research models. To check current incidents and rescore local archives, use `bash deploy/london --neon` with NEON_DATABASE_URL configured locally. This reads current borough totals with the Phase 5 retraining consistency checks. Keep the connection string private.

To issue tomorrow's forecast, first verify the London bank holiday calendar for tomorrow. Run `bash deploy/london --neon --holiday no` on the preceding day before 18:00 London time, using `yes` for a holiday. A lagging incident source blocks issuance. The source must extend at least through today because its final day is treated as incomplete. The prior 30 days must be complete. Never fill missing incidents with zero. Each date is saved once to `data/london/issued-YYYY-MM-DD.csv` with model version and recording time. Keep these files locally backed up. There is no automatic schedule for this command.

Each Neon check evaluates saved forecasts against completed days with all 33 boroughs, separately for each uninterrupted series of forecast dates. A pending review can include scored days before a full 28-day window is available. The default snapshot shows historical results only.

## Historical hazmat review · 20 December 2026

The October flag covers the August backtest fold. Its selected estimator was histogram gradient boosting. The registered random forest was selected for the November refit, so this flag cannot establish degradation of that registered version.

| London borough-day measure | 11 Jul–2 Oct | 3–30 Oct |
|---|---:|---:|
| At least one hazmat attendance | 276 / 2,772 | 124 / 924 |
| Observed frequency | 9.96% | 13.42% |
| Mean calibrated probability | 11.57% | 14.10% |
| Calibrated Brier loss | 0.088896 | 0.114203 |
| Expanding mean Brier loss | 0.088413 | 0.114216 |
| Within-period event variance | 0.089653 | 0.116190 |

The 28.5% increase in loss exceeded the 10% alert threshold. The increase in event variance alone was 0.02654, slightly larger than the 0.02531 loss increase. Variance here is p(1−p) for each period's observed frequency, a retrospective reference unavailable at issue time. The expanding mean also deteriorated. Restricting the comparison to 1 August–2 October to hold the selected model fixed gives a prior loss of 0.092618, still triggering review.

Loss rose in 22 of 33 boroughs. Enfield, Wandsworth, Waltham Forest, Brent and Hammersmith and Fulham accounted for 61% of the net increase, calculated by summing their changes in mean squared probability error and dividing by the sum across all boroughs. Each has only 28 recent observations. These results identify where the change occurred, without establishing its cause.

Keep the alert and compare prospective registered forecasts against the expanding mean when outcomes arrive. No model change follows from this window alone. Reproduce using the hazmat_event predictions.csv and selection.csv under extended run 20261220T155157Z, with actual as the binary outcome and calibrated as the monitored probability.

## Publish London and enable automatic retraining

Run `bash deploy/launch` from the repository on the connected machine with the local Phase 4 and 5 outputs, the deployment CLI, a Wrangler login and GitHub CLI access to Mohammedmz4/hazardwatch-uk. The script uses the existing main branch workflow. It does not push repository changes. Keep both provider accounts on free plans with paid usage disabled. No API keys are embedded in the site.

- `bash deploy/launch check` tests the Worker with disposable SQLite databases, exercises HTTPS dashboard controls in a simulated DOM and runs Wrangler's dry run with placeholder IDs.
- `bash deploy/launch dashboard` resolves the three existing D1 databases and deploys hazardwatch-london-dashboard to a public workers.dev address. It verifies the page and /feeds.json. If first-time workers.dev registration is requested, complete it in your terminal. The generated page includes only borough boundaries, replay estimates and historical summary fields. No local web server is needed. Collector statuses and public readings refresh every five minutes while open. The replay remains frozen until rebuilt. Missing feeds show as unavailable.
- `bash deploy/launch training` checks HW_NEON_ENABLED, sets HW_RETRAIN_ENABLED=true and requests a manual eligibility run on main. Watch for WAIT_FOR_DATA, WAIT_FOR_COVERAGE or CHALLENGERS_ONLY. Subsequent successful scheduled or manually dispatched Phase 1 or Phase 2 runs check for at least 28 additional days and 120 days of complete recent history. Keep the retrain-state artifact. Review candidate artifacts within seven days. Models are never automatically promoted. The current workflow uses incident counts and context. Environmental training remains separate.

To pause automatic training use `gh variable set HW_RETRAIN_ENABLED --body false --repo Mohammedmz4/hazardwatch-uk`. To take the dashboard offline disable the public route of hazardwatch-london-dashboard only. Leave the three collectors and their databases intact.
