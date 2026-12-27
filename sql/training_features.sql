-- Training features for one ingest date range.
-- class_label is selected for evaluation. The trainer must not use it as a feature.
-- Replace the database and table names with the Glue crawler output before running.
SELECT
  tenant_id,
  event_id,
  time_seconds,
  v1, v2, v3, v4, v5, v6, v7, v8, v9, v10,
  v11, v12, v13, v14, v15, v16, v17, v18, v19, v20,
  v21, v22, v23, v24, v25, v26, v27, v28,
  amount,
  class_label
FROM p9_fraud.events
WHERE dt BETWEEN '2013-09-01' AND '2013-09-02';
