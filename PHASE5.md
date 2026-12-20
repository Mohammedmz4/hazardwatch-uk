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

Before considering promotion, compare candidate and benchmark on the same new dates, check calibration and large misses, and verify that every feature is available by forecast time. The original training cutoff is 30 October 2026. Weather inputs were disabled. No automatic promotion, retraining schedule or deployment is active.
