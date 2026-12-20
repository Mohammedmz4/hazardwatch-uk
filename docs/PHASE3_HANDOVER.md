# Phase 3 handover · closed

For current tasks, start with the [London operations handover](HANDOVER.md).

[Run 50628585129](https://github.com/Mohammedmz4/hazardwatch-uk/actions/runs/50628585129) completed the analysis on 20 December 2026. The first run failed because the closing midnight was missing. The corrected workflow validates the available time window, exports Neon aggregates in one read-only transaction and executes six notebooks without database credentials.

- [Phase 3 results and data limitations](../PHASE3.md)
- [Notebook source](../notebooks/phase3)
- [Analysis workflow](../.github/workflows/analysis.yml)
- [Phase 4 forecast evaluation](../PHASE4.md)

Keep the extracted report directory `data/phase3/cloud-50628585129/` with its original `map.html`. The dashboard builder reads the 33 ONS boundary paths from that file. CI retains the report artifact for only three days. A later run on changed data produces a different snapshot.
