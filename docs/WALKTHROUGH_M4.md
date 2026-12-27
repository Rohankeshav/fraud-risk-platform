# M4 walkthrough: online scoring

Milestone 4 scores each queued event with the model artifact from milestone 3, applies the
tenant threshold and amount rule, and stores the decision. `GET /decisions/{event_id}` returns
that decision to the tenant that owns it.

**Nothing was deployed.** There were no AWS credentials and no Docker, so the scoring Lambda
was not built or invoked on AWS. Latency below is measured only inside the unit tests, as a
non-negative duration. No throughput or percentile was recorded.

## Files

### `src/fraud_risk/scoring/decision.py`

`score_event` builds the feature vector with `feature_vector_from_mapping`, the same feature
function as training. It does not read `class_label`. The tenant threshold overrides the
model threshold when a settings row exists. An amount at or above `amount_review_at` forces
`review` and adds a reason. `latency_ms` times the local feature and score call.

### `src/fraud_risk/scoring/store.py`

A decision is keyed by `tenant_id` and `event_id`. `put_if_absent` uses a conditional write,
so a repeated SQS delivery does not replace the first decision. Tenant settings default to
the model threshold and no amount rule.

### `src/fraud_risk/scoring/worker.py`

`score_queue_message` scores one message. `read_decision` checks the API key for the tenant
in `x-tenant-id` and returns 404 when that tenant has no decision for the event id. Another
tenant's key cannot read the row, and the same key pointed at the wrong tenant returns 401.

### `src/fraud_risk/scoring/handler.py`

The SQS handler reports failed message ids so Lambda can retry only those records. The model
is downloaded from `s3://<bucket>/models/model.joblib` once per container. The read handler
is the HTTP API entry point.

### `infra/terraform/scoring.tf`

Provisioned tables `p9-decisions` and `p9-tenant-settings`, the scoring function and its
queue mapping, and the read function on the existing HTTP API. Capacity stays inside the
DynamoDB always-free allowance together with the milestone 2 tables.

## Interview questions

**Q1. How do training and scoring stay aligned?**
Both call `fraud_risk.features`. The saved artifact also stores `feature_names`. A new
feature has to be added in that one function.

**Q2. Why can SQS deliver the same event twice?**
Ingest can crash after sending the message and before marking the idempotency row accepted.
The scorer's conditional write keeps the first decision.

**Q3. Why is the measured latency not a production number?**
The unit test times one in-process score. It does not include API Gateway, SQS, a cold
start, or DynamoDB. Those need a deployed run, which has not happened.
