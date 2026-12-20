# Combined London gauge collector

One independent Worker polls the Environment Agency for river stage, rainfall, river flow and groundwater. It uses one D1 database and one hourly schedule. It leaves the flood warning and weather Workers alone.

## Check all feeds

From the repository root run `bash deploy/environment check`. It uses Node, including the VS Code Server installation if needed. No credentials are required. The script searches within 35 km of central London, examines up to 12 nearby eligible series per feed (24 for groundwater), and selects up to three distinct recently reporting stations per feed. It requires at least one per feed. If no recent groundwater series is found but a valid older reading exists, the newest such well is monitored as stale until it updates. Empty or invalid series cannot qualify. Rainfall must be 15-minute totals in mm. Stage excludes tidal and downstream levels. Negative level readings relative to local datums can be valid. This is a sample of local gauges, not coverage for every borough.

Success produces data/environment/stations.json and data/environment/worker.mjs. Keep a copy of the manifest when deploying. A later discovery can select different sites. If discovery fails, do not deploy a previous generated file.

## Deploy once

If Wrangler and npx are missing, run `bash deploy/environment setup` from a Conda terminal. This installs Node 24 with npm in the ignored data/environment/cli prefix, opens Cloudflare browser login and continues through deployment. Review the authorization prompt. No system package installation is required. With Node 22+, Wrangler or npx, and an authenticated Cloudflare account, run `bash deploy/environment deploy`. Both setup and deploy reuse data/environment/stations.json when present and regenerate the Worker from the local template. Run check explicitly to refresh gauge selection. Deployment creates or reuses hazardwatch-environment, applies the schema, and deploys hazardwatch-environment-monitor with binding DB and one UTC cron at minute 23 of every hour. It uses the selected Wrangler account. Check your account before running. Use `npx wrangler@4 login` if needed. No API key belongs in the repository. The deploy command can update that named Worker.

If the CLI is unavailable, run the check and use the Cloudflare dashboard once:

1. Create D1 **hazardwatch-environment**. Execute cloud/environment.sql in its console.
2. Create **hazardwatch-environment-monitor**. Paste the complete generated data/environment/worker.mjs into the editor. The source template in cloud/ has no gauges. Bind DB to the new database. Keep public routes disabled.
3. Deploy and set a single cron trigger `23 * * * *`. Remove that trigger to pause the collector.

After the first poll use `bash deploy/environment status` or query D1:

```sql
SELECT kind, status, count(*) AS gauges FROM env_health GROUP BY kind,status;
SELECT * FROM env_health ORDER BY kind,label;
SELECT * FROM env_rain_hourly ORDER BY start_utc DESC LIMIT 10;
```

An empty health result means no stored poll. The per-gauge status reflects the most recent poll. Stage readings older than three hours, flow or rain older than six hours and groundwater older than 48 hours are labelled stale. A collector silent for 90 minutes is marked stale. These are initial monitoring thresholds. Groundwater can arrive much less frequently. Review logs for missed runs and check the first two poll timestamps.

## Data and limits

The Worker fetches the last 16 readings per measure. There is overlap across polls. Independent request failures are recorded without discarding successful gauges. Identical consecutive values for the same measure and timestamp are skipped. Revisions append to env_observations with a D1 availability time. env_readings and the four feed views show the latest revision. For machine learning, restrict availability to the forecast issue time before selecting the latest revision. Never add levels across gauges, combine incompatible units or treat a gauge as a confirmed incident. Hourly rainfall is null unless all four quarter hours are present. Long interruptions can leave unrecovered gaps.

Up to 12 gauges means up to 12 EA requests per hour and one D1 batch. Monitor actual D1 storage, row operations and Worker CPU in Cloudflare. No automatic paid upgrade, automatic deletion, or alerts are configured. Export data and verify backups before approaching quotas. Free-tier performance still needs a live run.

Data source: [Environment Agency real-time flood monitoring API](https://environment.data.gov.uk/flood-monitoring/doc/reference) and [rainfall documentation](https://environment.data.gov.uk/flood-monitoring/doc/rainfall). This uses Environment Agency flood and river level data from the real-time data API (Beta), under the Open Government Licence v3.0. Research only.

Run `node cloud/test-environment.mjs` with Node 22.13+ to exercise the collector against simulated responses and disposable SQLite.

## London research features

From the project root run `bash deploy/features --preview` to inspect the next open forecast issue using readings available now. The command reads both D1 archives with the existing Wrangler login and writes `data/london/features/preview.json`. Empty lists indicate no eligible data. A preview changes as new readings arrive. It is never a final training row.

Run `bash deploy/features` for the most recent completed 18:00 London issue, or supply a target day such as `bash deploy/features 2026-12-22` after 18:00 London time on 21 December. The output filename uses the target day. Each export includes the UTC issue and data cutoffs. Only forecasts available by the cutoff qualify. The export preserves request and availability times for all 33 boroughs. An incomplete borough set fails validation.

For each measure, limit both observation and availability times before choosing the latest eligible revision. The status refers to the reading age. Missing or stale latest readings have a null value. Level, flow and groundwater changes use exact 1, 6 and 24 hour differences from the latest fresh reading, in the gauge's own units. Irregular sampling may leave gaps. Rain totals use 1, 6, 24 and 72 elapsed hours ending at 17:00 London time for the 18:00 issue, allowing for collection delay. A preview uses the previous whole hour as its endpoint. Every quarter hour in the window must be present. The stored rain reading is a single quarter-hour total.

The output keeps gauge series separate from borough forecasts. It does not assign a gauge to a borough or modify registered models. Sources include Environment Agency data under OGL v3.0 and Open-Meteo weather under CC BY 4.0.

## Retrospective archive coverage

Run `bash deploy/backfill` in a connected terminal for a sample of 1 November 2023, 1 May 2025 and 30 October 2026. Each date streams a national [Environment Agency readings CSV](https://environment.data.gov.uk/flood-monitoring/archive). If the short CSV returns HTTP 404, the tool tries the full CSV before marking the archive missing. Only exact measure IDs in the local manifest are retained. Inspect sample.csv under data/environment/archive in the folder printed by the command. Nominal samples assume the current station period. An observed match alone does not establish completeness. Missing IDs may reflect identifier changes or discontinued stations.

If the sample supports further work, use bounded dates, for example `bash deploy/backfill --start 2026-10-24 --end 2026-10-30`. Each additional uncached day requires another national download. The command reuses completed daily files for the same manifest. It records missing archives separately from absent readings and real zeroes. It writes only local research files.

EA daily dumps allow for late telemetry and do not establish when individual values first became available. Do not use observation timestamps as historical availability timestamps or mix these dumps with the D1 issue-time archive. Historical associations can be studied separately. The registered models remain unchanged. Contains Environment Agency data under Open Government Licence v3.0.

### Historical coverage checks

The daily coverage report separates readings on the expected UTC grid from extra observations between slots. Extra readings never replace missing slots. For 30 October 2026 the local sample contains 11 complete grids and 89 of 96 expected slots for Lea Bridge flow, despite 150 distinct flow timestamps.

Run `bash deploy/backfill --hydrology` to check the same three dates against the [Environment Agency Hydrology API](https://environment.data.gov.uk/hydrology/doc/reference). This requests nearby station metadata and requires an exact telemetry station reference, the requested property and units, compatible period when specified, and Stage for river levels. Counts represent distinct timestamps with numeric readings, before quality screening. Zero matches may reflect differing identifiers or sampling methods. Compare statistics, datums, quality flags and overlapping values before using any candidate. Separate files under data/environment/hydrology retain the provider metadata. They never enter D1 or model training.

Run `bash deploy/backfill --review` for the local sample quality report. Supply `--review --start 2026-10-01 --end 2026-10-30` to download a bounded range for the sampled candidates in four-day requests. Completed nonempty files are reused. The screen requires numeric, Good readings on the nominal grid with no explicit missing, invalid or incomplete flags. Unchecked and suspect readings stay in the original files. Empty days count as zero accepted slots, never zero rainfall. Shared clock slots compare literal timestamps only because Hydrology can omit timezone offsets. A complete day does not establish series equivalence or historical issue-time availability.
