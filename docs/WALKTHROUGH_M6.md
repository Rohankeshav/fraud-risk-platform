# M6 walkthrough: tenants, drift, and monitoring

Milestone 6 keeps each tenant's settings behind that tenant's API key, checks whether recent
Amount and V1 means moved away from the training reference, and declares CloudWatch alarms,
a dashboard, X-Ray tracing, and an SNS topic.

**No alarm, trace, or drift metric was created or observed in AWS.** The drift check was run
in unit tests on made-up numbers. Bedrock explanations are not included.

## Files

- `src/fraud_risk/tenancy.py` updates settings only when the API key matches that tenant.
- `src/fraud_risk/drift.py` flags a column when the recent mean differs from the training
  mean by more than one training standard deviation. V1 is monitored because the generator
  shifts V1 and Amount. That does not give V1 a business meaning.
- `infra/terraform/monitoring.tf` declares the SNS topic, the scoring-error alarm, the drift
  alarm, and the dashboard.
- Ingest and scoring Lambdas set X-Ray tracing to `Active`.

The scoring path already reads per-tenant settings. This milestone adds the write rule and
the isolation test: north's key cannot change south's settings.

## Interview questions

**Q1. Why monitor Amount and V1?**
Those are the two columns the seeded generator shifts when drift is injected. A production
check would monitor every model input. This check is the one the replay can exercise.

**Q2. Why is a mean shift not enough to retrain automatically?**
A mean can move because of one tenant, a short window, or the injected shift. The alarm
asks a person to look. Retraining stays a separate step.

**Q3. Why leave Bedrock out?**
An explanation is optional and billed per token. The decision already stores the score,
the threshold, and the reasons. Those reasons are enough to review a flagged event without
a model call.
