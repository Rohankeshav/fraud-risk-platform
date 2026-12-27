-- Comparison query for the unpartitioned JSON copy of the same events.
-- Run it in the p9 workgroup and record DataScannedInBytes and engine time.
-- Those numbers are not filled in until the query has actually run.
SELECT COUNT(*) AS event_count
FROM p9_fraud.events_json_unpartitioned;
