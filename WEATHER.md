# London weather collection

## Deploy separately from the flood service

Use this for non-commercial research. Keep the existing hazardwatch-live-monitor Worker and hazardwatch-floods database unchanged. The repository contains a new Worker and database schema. A Git push does not deploy either.

1. From the project directory, run `node cloud/check-weather.mjs` with Node 22 or newer. This calls both providers without writing anything. The model and forecast checks each require 33 locations. One to four reporting airports are accepted. If Node is only in VS Code Server, use `"$HOME"/.vscode-server/cli/servers/*/server/node cloud/check-weather.mjs`.
2. In Cloudflare D1 create **hazardwatch-weather**. Paste [cloud/weather.sql](cloud/weather.sql) into that database's console and execute. Verify with `SELECT * FROM wx_health;`. Expect three waiting rows before the first scheduled collection.
3. Create a new JavaScript Worker named **hazardwatch-weather-monitor**. Replace the entire starter script with [cloud/weather.mjs](cloud/weather.mjs). Bind the new D1 database as **DB**. Deploy the code and binding before adding a schedule. Disable public routes. HTTP requests return 404 by design.
4. Add one Cron Trigger, `7 * * * *`, at seven minutes past each UTC hour. The first poll collects forecasts even between six-hour cycles. Further forecast requests run once per 00, 06, 12 and 18 UTC cycle. If a cycle failed, the next hourly poll retries during that cycle. A missed historical forecast is never backdated.
5. After the first trigger check Worker logs, then run [cloud/weather-check.sql](cloud/weather-check.sql) statements individually. Verify 33 boroughs on each of seven future London dates. After a second hourly poll verify that the model timestamp advances. Check that the next six-hour cycle produces a new forecast snapshot while earlier versions remain. Check CPU use, account usage and actual database size in the dashboard. To pause collection, remove only this Worker's cron trigger. Retain the database.

## Read the archive

- **wx_hourly** contains Open-Meteo hourly model estimates for the beginning of the sampled hour in UTC. Air temperature is in °C, humidity and cloud cover in percent, pressure in hPa, wind and gust in m/s, wind direction in degrees and rain in mm over the preceding hour. Rain excludes the separate showers and snow fields. The points use the interior of each ONS borough polygon. The returned model grids may be shared.
- **wx_stations** contains sampled airport METARs from NOAA Aviation Weather Center. EGLL, EGLC, EGKB and EGWU are queried together. Reports older than two hours are excluded. A partial response is preserved and labelled partial. Wind is in knots and direction can be variable. Repeated observations retain the original observed_utc. These reports cannot measure conditions in every borough.
- **wx_forecasts** stores seven daily maxima for temperature and gusts plus daily rain totals, starting tomorrow. Each version is keyed by its sampling hour. The column issued_utc is our request time for a snapshot of Open-Meteo Best Match. It is not a provider model initialisation time. available_utc is D1 insertion time. Only versions recorded by the issue cutoff may enter model evaluation. The current Phase 4 models still exclude weather.
- **wx_daily_accuracy** compares the noon UTC next-day forecast maximum with the highest sampled station temperature for a completed London date, requiring at least 20 distinct UTC observation hours. The noon snapshot must be stored before 17:00 UTC on the preceding date. This conservative gate also respects the summer issue cutoff. Hillingdon has two station comparisons. Airport samples and model points differ in space and timing. This diagnostic cannot establish borough-wide accuracy or validate rainfall.
- **wx_errors** records failed source requests or validation failures. Check Worker logs as well because database or CPU failures can prevent logging. Successful batches are independent. A failed scheduled event may still contain other successfully archived sources. Use wx_health before treating any row as current.

For an initial forecast export select the fields expected by hazardwatch/forecast_weather.py. Export bounded date ranges as CSV and keep every vintage. This view will not fill historical gaps.

```sql
SELECT day,borough,issued_utc,available_utc,forecast_rain_mm,forecast_max_c,forecast_gust_ms
FROM wx_forecasts
WHERE slot_utc >= strftime('%Y-%m-%dT%H:%M:%fZ','now','-7 days')
ORDER BY day,borough,available_utc;
```

## Budget and attribution

The design uses 24 hourly polls with 24 model requests, 24 station requests and normally four forecast requests per day. Counting 33 locations separately gives 924 Open-Meteo location requests before retries and provider weighting. One D1 row holds an entire successful batch, normally 52 rows per day. No historical records are automatically deleted. Monitor D1 sizes, export and verify backups before capacity is reached. Cloudflare's free plan includes 500 MB per D1 database and a 10 ms scheduled CPU budget per invocation. Account quotas are shared. Pause and investigate repeated failures before considering any paid plan.

- [Open-Meteo forecast API](https://open-meteo.com/en/docs), weather data by Open-Meteo under CC BY 4.0. Collection changes include borough mapping, unit selection and snapshot timestamps. Retain attribution on redistribution. Check [non-commercial conditions](https://open-meteo.com/en/terms) and [quotas](https://open-meteo.com/en/pricing).
- [NOAA Aviation Weather Center](https://aviationweather.gov/data/api/) for station reports. Research only, unsuitable for navigation or emergency decisions.
- [ONS geography](PHASE2.md) via the project's May 2024 borough boundaries. Contains OS data © Crown copyright and database right 2024. Contains National Statistics data © Crown copyright and database right 2024.
- [Cloudflare Workers limits](https://developers.cloudflare.com/workers/platform/limits/), [D1 limits](https://developers.cloudflare.com/d1/platform/limits/) and [D1 pricing](https://developers.cloudflare.com/d1/platform/pricing/).

Run `node cloud/test-weather.mjs` using Node 22.13+ for fixture and SQLite tests. These tests use no credentials or live APIs.

## Check recent London forecast inputs

After the first forecast poll, run `bash deploy/weather-export` from a terminal signed in to Cloudflare with the deployment tools installed. This reads the latest four forecast batches from D1 and replaces `data/weather/recent.csv` only after validation. Each target day in each snapshot must cover all 33 boroughs. Keep both timestamps when selecting inputs with `as_of_weather`, which enforces the previous day's 18:00 London cutoff. A late first poll can leave tomorrow without eligible data. This rolling sample cannot cover the historical training period. The registered candidates remain unchanged.
