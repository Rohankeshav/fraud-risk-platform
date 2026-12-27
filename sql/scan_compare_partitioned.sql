-- Comparison query for the partitioned Parquet table, limited to one day.
-- Run it in the p9 workgroup and record DataScannedInBytes and engine time.
SELECT COUNT(*) AS event_count
FROM p9_fraud.events
WHERE dt = '2013-09-01';
