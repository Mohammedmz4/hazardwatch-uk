# HazardWatch UK

Phase 1 covers London Fire Brigade (LFB) attendances and Environment Agency flood warnings around Greater London. Historical incidents, selected news reports and current warning areas measure different things. Keep their counts separate.

```mermaid
flowchart LR
    LFB[London Datastore] --> ETL[Monthly GitHub Actions ETL]
    ETL --> SQLite[Full SQLite snapshot]
    SQLite --> QA[Quality checks and PostGIS restore test]
    QA --> Neon[Neon PostGIS analytical table]
    EA[Environment Agency] --> Worker[Cloudflare Worker every 15 minutes]
    Worker --> D1[D1 latest snapshot and status views]
    Reports[Reviewed LFB reports] --> Index[Separate local report index]
```

**Verified baseline, 19 December 2026** · [GitHub run 50511255756](https://github.com/Mohammedmz4/hazardwatch-uk/actions/runs/50511255756) published the compact snapshot. The Neon query returned 420,249 unique incidents with 420,249 mapped locations, 33 distinct borough labels and a 128 MB table including indexes. Coverage spans 1 November 2023 to 30 October 2026. Both workbooks omit 31 December 2023 and the final month is partial. Local checks found 83 unresolved timestamps and 259,730 locations dependent on rounded grid coordinates.

The D1 console showed a fresh snapshot at 17:49:39 UTC with zero returned areas. This records a successful collection. For ongoing monitoring, check that the timestamp advances. See [Phase 1 data dictionary and checks](PHASE1.md), [cloud setup](CLOUD.md) and [operations](OPERATIONS.md). Local execution is optional.

## Run from the repository root

Use Python 3.11 or 3.12 and allow several GB of free memory for the workbooks. The loader reads the first sheet of each workbook into memory.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover -s tests
PYTHONPATH=. python tests/check_notebook.py
python -m hazardwatch.etl
python -m hazardwatch.analysis
python -m hazardwatch.quality
python -m jupyter lab notebooks/london.ipynb
```

The default command requests the [DataPress catalogue entry](https://data.london.gov.uk/api/v3/dataset/em8xy) using the [documented GET API](https://datapress.com/docs/api/dataset-get/). It saves catalogue JSON and incident files under data/raw, excluding metadata and the 2009 archive. It prints SHA-256 digests, date bounds, row counts and flag totals. Archive the raw folder and run log before refreshing if older releases are needed. An alternative is to download the two recent workbooks from the [London Datastore](https://data.london.gov.uk/dataset/london-fire-brigade-incident-records-em8xy) and pass their paths in ascending release priority.

```bash
python -m hazardwatch.etl "data/raw/older.xlsx" "data/raw/newer.xlsx"
```

The inspected listing showed a 2009–2017 CSV, 2018–2023 spreadsheet, January 2024–April 2026 spreadsheet and metadata workbook. This is a cached listing. The description says monthly updates while the frequency field says quarterly. Check the actual final date. The separate mobilisation dataset counts vehicle deployments. Contains public sector information licensed under the [Open Government Licence v2.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/2/). Source London Fire Brigade via London Datastore.

## Historical data contract

The SQLite file data/hazardwatch.sqlite uses source-specific tables. Future brigades should have their own loaders and identifiers scoped to the provider. Preserve all incident groups, including false alarms and attendances beyond London. Use borough codes or boundaries for a strict Greater London subset.

* lfb_incidents covers the latest 36 calendar months ending with the maximum call date. For April 2026 this means May 2023 onwards. The final month may be partial. Absent months block publication. Inspect days observed and counts for gaps within months. Raw files preserve all original fields and dates.
* All source columns remain available. Whitespace is trimmed and blank strings become SQL NULL. Source identifiers remain text. For repeated IncidentNumber values the last input row wins. lfb_duplicates retains all competing rows for review. lfb_rejected holds unparseable dates and in-window rows missing identifiers. Staged historical tables replace the previous snapshot within one transaction.
* Europe/London local times include offsets. UTC is stored separately. Missing, invalid, ambiguous and nonexistent times remain unresolved with status flags. Dates still support daily analysis.
* Only coordinate pairs within a broad UK bounding box populate valid_lat and valid_lon. The check cannot establish borough membership, precision or whether a point is on land. Missing positions are never imputed.
* The [archival CSV preview](https://www.data.gov.uk/dataset/ca0fd98f-0ad2-48cd-b7b6-e05dc1bb636b/london-fire-brigade-incident-records2/datafile/b4c45fb7-637f-410c-b8db-33187eab5d5d/preview) lists 39 fields including property, ward, station, response and cost information. The notebook enumerates the imported schema and observed category combinations.

| Topic | Screening method |
|---|---|
| Fires | IncidentGroup equals Fire |
| Gas leaks | Gas leak, escape or release wording |
| Hazardous materials | Hazmat, hazardous materials or substances |
| Chemical incidents | Chemical or acid spill wording |
| Carbon monoxide | Full name or selected CO phrases |
| Environmental incidents | Environmental, pollution, oil spill or flooding wording |

Except for fires, these are provisional text searches over IncidentGroup, StopCodeDescription and SpecialServiceType. They may overlap or include alarms. Broad service labels can hide the substance involved. Review the notebook frequency table before interpreting matches. Do not infer a specific gas or chemical from a generic hazardous materials label.

## Recent reports

The [public incident listing](https://www.london-fire.gov.uk/incidents/) offers borough filtering, pagination, detail links and updates. Treat it as editorial coverage. No documented public reports API, feed, automated reuse permission or numerical rate limit was verified. The [robots file](https://www.london-fire.gov.uk/robots.txt) was inaccessible to the web reader. The Datastore licence cannot be assumed to cover site articles.

LFB website polling is disabled. Before enabling it, confirm terms and robots directives with LFB, prefer an approved feed, identify the client, cache responses, serialise requests, obey any stricter limits and Retry-After, and stop on access denial. Avoid copying article text and images. Reviewed listing metadata can be loaded manually.

```bash
python -m hazardwatch.reports tests/reports.csv
```

This imports three genuine December 2026 listing entries into lfb_reports, keyed by URL. Use the same CSV header for subsequent imports. The displayed local time is not assumed to be publication time. Updating the same URL replaces its metadata. Multiple reports may concern one event.

## Verification

tests/lfb.csv transcribes selected fields from the [LFB disclosure 6531.1, pages 2–3](https://www.london-fire.gov.uk/media/6611/65311_response.pdf). Tests replay the same row to exercise deduplication and use isolated clock values to check daylight saving. The notebook check validates its format and executes code cells in a temporary database with a one-month test window. No test attendance enters the production database. After a full run inspect the coverage, unresolved times, coordinates, duplicate conflicts, rejected rows and labels before using the snapshot.

## Geography and classifications

Run python -m hazardwatch.analysis after each ETL, including local workbook imports. Refresh invalidates the previous derived table. lfb_analysis joins lfb_features one-to-one to lfb_classified by IncidentNumber. Query group_label, StopCodeDescription and SpecialServiceType for source categories. detailed_label favours service type then stop code. family retains Fire, False Alarm and Unspecified and groups Special Service labels using GROUPS in hazardwatch/analysis.py. Unknown special services go to Review. No substance is inferred. The complete crosswalk and cross-tabulations by property, borough, local hour and month are under data/results/analysis. Counts measure attendance volume and have no exposure denominator.

grid_lat and grid_lon use the rounded National Grid pair, inverse Transverse Mercator and approximate seven-parameter Helmert transformation from the [OS guide](https://www.ordnancesurvey.co.uk/documents/resources/guide-coordinate-systems-great-britain.pdf). map_lat and map_lon prefer valid published values. Always retain location_source. Use rounded coordinates for area analysis only. Never infer a residential address. Across 160,519 published pairs median separation was 39.7 m and the 95th percentile was 60.0 m. These are comparison distances including grid rounding, not surveyed accuracy.

## Delivery and live input

GitHub Actions verifies code and builds the worker on pushes and pull requests. Manual and monthly refreshes also exercise ETL, PostgreSQL/PostGIS and backup recovery on temporary infrastructure. See [Operations](OPERATIONS.md) for deployment, monitoring and recovery. Keep raw files, SQLite and granular exports out of Git.

The live source is separate from emergency calls. This uses Environment Agency flood and river level data from the [real-time data API (Beta)](https://environment.data.gov.uk/flood-monitoring/doc/reference). The 35 km search around central London can include nearby counties and is not an administrative boundary. This is a research feed, unsuitable for emergency decisions.

### Optional local fallback

Pause the Cloudflare trigger before switching to local polling. Run python -m hazardwatch.floods from the activated environment on a connected host. A successful request writes data/floods.sqlite. ea_sync records the last success even for empty responses. ea_warnings includes withdrawals. ea_active excludes level 4 and hides data after 30 minutes. Check ea_sync before interpreting empty results. Failed requests preserve the previous snapshot. The timer is optional and disabled by default. For the existing Linux installation, after confirming one successful pull, use

```bash
install -Dm644 deploy/hazardwatch-floods.service ~/.config/systemd/user/hazardwatch-floods.service
install -Dm644 deploy/hazardwatch-floods.timer ~/.config/systemd/user/hazardwatch-floods.timer
systemctl --user daemon-reload
systemctl --user enable --now hazardwatch-floods.timer
journalctl --user -u hazardwatch-floods.service -n 20
```

Stop with systemctl --user disable --now hazardwatch-floods.timer. Requires an active user service manager. Adjust both service paths if moving the repository.

The [EA pollution dataset](https://www.data.gov.uk/dataset/c8625e18-c329-4032-b4c7-444b33af6780/environmental-pollution) covers closed major and significant environmental incidents. It is a separate candidate for contextual analysis. No shared LFB identifier or reliable substance join was established. The [national incident datasets](https://www.gov.uk/government/statistics/fire-statistics-incident-level-datasets) also do not establish substance labels for these LFB rows.

## Apache Airflow pilot

See [Airflow setup and schedule handover](AIRFLOW.md) for four initially paused DAGs, Docker Compose and local monitoring.

## Free cloud path

Follow [cloud setup](CLOUD.md) for opt-in Neon publishing and scheduled Cloudflare flood monitoring. No AWS deployment is required.

## Phase 2 · London enrichment

[Baseline findings, sources and manual cloud workflow](PHASE2.md) cover bank holidays, rainfall, census density, borough boundaries and hourly weather.

## Phase 3 · London analysis

[Explore six notebooks, the interactive map and the read-only cloud workflow](PHASE3.md). Start with the [quality notebook](notebooks/phase3/01_data_quality.ipynb).

## Phase 4

[Multi-hazard forecasting, nested validation and saved models](PHASE4.md)

## Phase 5

[Local MLflow registry and candidate verification](PHASE5.md)

## Weather collection

[Deploy the separate weather Worker and verify archived forecast versions](WEATHER.md)

## Environmental measurements

[Combined gauge collection and archive](ENVIRONMENT.md)
