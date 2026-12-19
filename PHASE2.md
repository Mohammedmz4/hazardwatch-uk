# Phase 2 · London enrichment

## Baseline evidence

The verified Phase 1 snapshot covers 1 November 2023 to 30 October 2026. Local analysis reconciles 420,249 attendances, 56,868 fires and 25,294 flooding attendances. It uses the reported family of each incident. It excludes news reports and Environment Agency warnings.

Across 24 bank holidays the brigade recorded 9,115 attendances, averaging 379.8 per day. The other 1,070 observed days averaged 384.2. These raw means do not control for weekdays or season. Daily rows retain 31 December 2023 with missing counts. December 2023 and October 2026 are excluded from complete-month comparisons.

September 2024 had the highest Heathrow rainfall among the 34 complete months at 114.8 mm. London recorded 936 flooding attendances that month. The counts include indoor flooding and do not establish rainfall as the cause. A single airport station cannot capture local storms across London.

Run `python -m hazardwatch.context` against the original SQLite database to reproduce data/phase2/london_days.csv and data/phase2/heathrow_months.csv. The fixed reference files are for this baseline. The monthly series uses full station months even when incident coverage is incomplete. The final column flags provisional Met Office observations. Temperature fields are monthly means of daily maxima and minima in degrees Celsius.

## Cloud workflow

In GitHub Actions, select Phase 2 enrichment and run it on main. It uses the existing NEON_DATABASE_URL secret and HW_NEON_ENABLED variable. The job reads the date range, fetches public data, checks it, and loads three new dimension tables and one view in a single transaction. The initial enrichment [passed on GitHub](https://github.com/Mohammedmz4/hazardwatch-uk/actions/runs/50520862755). Feature publication adds the tables and views below. It does not write to hw_cloud.incidents or D1. Only the calendar range and grid points are needed for weather requests. After successful Phase 1 refreshes on main with Neon enabled, GitHub calls the enrichment workflow. Manual dispatch remains available for retries. Phase 1 and Phase 2 commit separately. A left join keeps new incidents visible with null fields until enrichment catches up.

| Neon object in hw_cloud | Grain and meaning |
|---|---|
| borough_context | One London borough code, Census 2021 persons per square kilometre, May 2024 generalised boundary, representative grid point |
| calendar | One Europe/London date, ISO weekday and England and Wales bank holiday name |
| era5 | One hourly UTC grid point, temperature °C, relative humidity %, preceding-hour rain mm, wind and gusts m/s and mean sea level pressure hPa |
| enriched | One incident, retaining the Phase 1 attributes and joining the context fields |

One point inside each borough polygon is snapped to the nearest 0.25 degree ERA5 grid. Boroughs may share cells. The authority code comes from the verified LFB name mapping, independent of rounded location. No residential locations are inferred. Weather is reanalysis, which may be revised. Simultaneous weather, complete-month totals and retrospective extreme percentiles can leak information into a forecast. Build time-lagged features using only data available before the eventual forecast time.

Use this verification query as hw_publisher. On the original snapshot expect 420,249 distinct incidents and 420,166 timed records. Do not interpolate the 83 unresolved clock times.

```sql
SELECT count(*) AS rows, count(DISTINCT incident_id) AS unique_ids,
       count(DISTINCT code) AS boroughs, count(call_utc) AS timed,
       count(utc_hour) AS weather_matches, count(holiday) AS holiday_attendances
FROM hw_cloud.enriched;
```

For an initial extreme weather screen, calculate the 99th percentile on distinct grid hours. A threshold derived from the full history is for retrospective exploration only. This screen does not classify official warnings.

```sql
SELECT lat, lon, percentile_cont(0.99) WITHIN GROUP (ORDER BY gust_ms) AS gust_p99_ms,
       percentile_cont(0.99) WITHIN GROUP (ORDER BY temp_c) AS temperature_p99_c
FROM hw_cloud.era5 GROUP BY lat, lon;
```

## Sources and reuse

- [Met Office Heathrow station series](https://www.metoffice.gov.uk/pub/data/weather/uk/climate/stationdata/heathrowdata.txt). Monthly extract retrieved 19 December 2026. Contains Met Office data © Crown copyright.
- [GOV.UK bank holidays](https://www.gov.uk/bank-holidays.json). The baseline uses the England and Wales division for 2023–2026. Contains public sector information licensed under the Open Government Licence v3.0.
- [Nomis Census 2021 bulk](https://www.nomisweb.co.uk/sources/census_2021_bulk), [ONS TS006](https://www.ons.gov.uk/datasets/TS006/editions/2021/versions/2). Population density is a fixed 2021 baseline, not annual population estimates.
- [ONS Local Authority Districts May 2024 UK BGC](https://www.arcgis.com/home/item.html?id=f3528c2d6d454edab74f2648cc6a45f6). Contains OS data © Crown copyright and database right 2024. Contains National Statistics data © Crown copyright and database right 2024.
- [Open-Meteo historical API](https://open-meteo.com/en/docs/historical-weather-api), ERA5 via Copernicus Climate Change Service. Attribute Open-Meteo under CC BY 4.0. The free service is restricted to [non-commercial use](https://open-meteo.com/en/terms). This workflow assumes non-commercial portfolio use. Provider limits and account quotas apply.

## Feature layer and quality gates

- hw_cloud.features contains one row per attendance. Local hour, month, meteorological season and weekday come from the London calendar. Hour and weekday use sine and cosine pairs. A commute window means 07:00–09:59 or 16:00–18:59 on non-holiday weekdays. This is a chosen definition, not measured traffic.
- hw_cloud.weather_history uses UTC and four extra days of ERA5 input. Sums use the 24 or 72 complete timestamps strictly before the incident hour. Temperature change compares the previous hour with 24 hours earlier. Previous-hour gusts ≥20 m/s, temperature ≥30 °C and temperature ≤0 °C are exploratory flags, not official warning thresholds. Reanalysis availability can lag the event. Validate data availability separately before using any feature for prediction.
- hw_cloud.borough_days contains one row per borough per calendar day. Area is in square kilometres from the generalised boundary on the WGS84 spheroid. Rates use [Nomis Census 2021 TS001](https://www.nomisweb.co.uk/sources/census_2021_bulk) usual residents as a fixed denominator. Visitors, commuters and changes since 2021 can bias comparisons. Keep rates on the daily table to avoid inadvertently using today's outcome as a predictor.
- prior_28d counts only the preceding 28 calendar days. A day with no London data is unknown. Zero borough incidents are inferred only on observed London days. For the verified baseline, 36,135 borough-days include 33 missing counts on 31 December 2023. 399,002 of 420,249 incidents have complete 28-day histories. The omitted date affects lookbacks through 28 January 2024.
- Missing populations, invalid windows, duplicate IDs or unmatched resolved hours abort the Phase 2 transaction. Features should be recomputed if the calendar or geography changes. Check the new job before relying on the updated layer.

```sql
SELECT count(*) AS incidents,count(DISTINCT incident_id) AS unique_ids,
       count(DISTINCT code) AS boroughs,count(call_utc) AS timed,
       count(rain_prev_72h_mm) AS weather_windows,count(prior_28d) AS histories
FROM hw_cloud.features;
SELECT count(*) AS borough_days, sum(n) AS incidents, count(*)-count(n) AS unknown
FROM hw_cloud.borough_days;
```
