# M5 walkthrough: offline pipeline

Milestone 5 catalogs the raw Parquet events, queries them with Athena, and defines a daily
Step Functions run. The schedule is created disabled so an apply does not start Glue and
Athena spend on its own.

**No Athena query was run.** Bytes scanned and query time before and after partitioning were
not measured. The SQL files are ready for that comparison. Local file sizes written by the
layout helper are not Athena measurements.

## Files

- `sql/training_features.sql` selects the model features and the label. The comment says the
  label is for evaluation, not as a feature.
- `sql/daily_report.sql` counts events and labeled frauds by tenant and day.
- `sql/scan_compare_unpartitioned.sql` and `sql/scan_compare_partitioned.sql` are the two
  comparison queries.
- `src/fraud_risk/offline/layout.py` writes the same events as unpartitioned JSON and as
  partitioned Parquet, and returns local byte counts.
- `src/fraud_risk/offline/compare.py` prints that the Athena comparison was not run. `--run`
  exits 2 rather than inventing a result.
- `src/fraud_risk/offline/retrain.py` trains only when the feature CSV exists.
- `infra/terraform/offline.tf` declares the Glue database and crawler, the Athena workgroup
  with a 100 MB scan cutoff, the state machine, and the disabled daily rule.

The crawler reads `raw/`. The state machine starts the crawler, waits until it is `READY`,
runs the training query and the daily report, then invokes the retrain function. The retrain
function fails if `/tmp/training_features.csv` is absent. Exporting the Athena result into
that path is part of the deployed run, which has not happened.

## Interview questions

**Q1. Why disable the daily rule?**
Glue crawlers and Athena queries spend credits when they run. The rule is in the
configuration so the schedule is reviewable, and it stays disabled until the operator turns
it on.

**Q2. Why set a bytes-scanned cutoff?**
Athena bills per terabyte scanned, with a 10 MB minimum per query. The workgroup cutoff
stops a query that scans more than 100 MB, which is far above this project's expected data
size and still small enough to catch a missing partition filter.

**Q3. Why is a local Parquet file size not the result the milestone asks for?**
Athena bytes scanned depend on the catalog, the partition filter, and the file format as
read by the service. A local file size does not include that. The comparison stays unmarked
until those queries run.
