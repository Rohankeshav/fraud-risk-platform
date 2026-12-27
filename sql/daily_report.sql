-- Daily counts by tenant. This query is not a fraud verdict.
SELECT
  tenant_id,
  dt,
  COUNT(*) AS event_count,
  SUM(CASE WHEN class_label = 1 THEN 1 ELSE 0 END) AS labeled_fraud_count
FROM p9_fraud.events
GROUP BY tenant_id, dt
ORDER BY dt, tenant_id;
