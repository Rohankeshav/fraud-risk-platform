# M2 walkthrough: ingestion

Milestone 2 accepts one transaction event, checks a tenant API key, and records the event
once. A retry with the same tenant and event id returns success with `duplicate: true` and
does not enqueue a second message. Accepted events are written to S3 as Parquet, partitioned
by tenant and the UTC date of ingestion, and a JSON copy is sent to SQS. A dead-letter queue
receives a message after five failed receives. Nothing in this milestone scores the event.

**Not done in the environment that wrote this:** no AWS credentials, so nothing was applied.
No Docker, so the Lambda image was not built or pushed. Tests use in-memory stores.

---

## 1. File by file

### `src/fraud_risk/auth.py`

`hash_api_key` stores only a SHA-256 hex digest. `api_key_matches` compares with
`hmac.compare_digest`. `new_api_key` returns 32 random bytes, URL-safe. The raw key is not
recoverable from the hash. SHA-256 is the right hash for a random key; a slow password hash
would add latency to every request.

### `src/fraud_risk/keys.py`

`fraud-risk-hash-key` prints a new key and its hash. The key is not written to disk.

### `src/fraud_risk/ingest/schema.py`

`IngestRequest` is the POST body. It accepts the generator's fields, including the optional
historical `class_label`. The label is stored for a later offline join. It is not a feature.
Ids must be short and free of spaces so they are safe in an S3 key. Components must be 28
finite numbers. Amount and time must be finite and non-negative.

### `src/fraud_risk/ingest/service.py`

`ingest_event` is the rule set, independent of AWS:

1. Missing or wrong key: 401. An unknown tenant also returns 401, so a caller cannot probe
   which tenant ids exist.
2. Invalid body: 400.
3. Reserve `tenant_id#event_id`. If it is already `accepted`, return 200 and `duplicate`.
4. Otherwise write Parquet, send SQS, mark accepted, return 202.

The same event id under two tenants is two events. A tenant's key cannot submit another
tenant's id, because the hash is looked up by the tenant id in the body.

A crash after the queue send and before `mark_accepted` can enqueue the event twice. The
object key includes the event id, so the S3 write is safe to repeat. Milestone 4 must treat
the event id as idempotent when it scores.

### `src/fraud_risk/ingest/parquet_event.py`

One accepted event becomes one Snappy Parquet object:

`raw/tenant_id=<tenant>/dt=<YYYY-MM-DD>/<event_id>.parquet`

The date is the ingest clock, because the dataset `Time` column is seconds since the first
transaction, not a calendar date. One file per event is chatty for Athena. Ingestion has no
batch buffer, and a retry can replace one object without rewriting a shared file. Milestone 5
is where scan cost is measured. Compaction is not part of this milestone.

### `src/fraud_risk/ingest/aws_adapters.py`

boto3 implementations of the four stores. The idempotency reservation is a conditional
`PutItem` with `attribute_not_exists(idempotency_key)`. Tests do not call these classes.

### `src/fraud_risk/ingest/handler.py`

API Gateway HTTP API payload 2.0. The API key is the `x-api-key` header. The handler builds
the AWS adapters from environment variables set by Terraform.

### `lambdas/Dockerfile`

Container image on the Lambda Python 3.12 base. pyarrow is about 180 MB unpacked and about
58 MB compressed, over the 50 MB direct zip upload limit, so the function is an image. The
function is not in a VPC.

### `infra/terraform/ingest.tf`

- Private S3 bucket, public access blocked, SSE-S3, bucket-owner-enforced.
- DynamoDB `p9-tenants` and `p9-idempotency`, provisioned, 2 read and 2 write units each.
- SQS `p9-events` and `p9-events-dlq`, `maxReceiveCount` 5.
- IAM role limited to those tables, the `raw/` prefix, the queue, and logs.
- Lambda image function, 512 MB, 15 second timeout.
- HTTP API route `POST /events`.

`lambda_image_uri` defaults to a placeholder so `terraform validate` can run before an image
exists. Apply must pass a real URI. This milestone did not apply.

DynamoDB stays provisioned so the tables can sit in the always-free allowance. The four
capacity units used here leave room for later tables under the 25/25 cap.

### Tests

`tests/test_ingest.py` covers the hash, the Parquet round trip, a retry, two tenants sharing
an event id, bad keys, invalid bodies, and the HTTP handler. `tests/ingest_fakes.py` is the
in-memory stand-in for DynamoDB, S3, and SQS.

---

## 2. Design choices

**Hashed API keys, not Cognito.** A tenant is a client business with one key. Cognito is the
alternative for human users. Hashed keys are smaller to explain and need no user pool. The
cost is that key rotation is an application concern: write a new hash, then stop accepting
the old one.

**Idempotency key is the event id, scoped by tenant.** The generator already produces a
stable id, and a retry reuses it. A separate `Idempotency-Key` header would also work. Using
the event id means the body and the dedupe key cannot disagree.

**Write S3 in the ingest function, and also enqueue.** Milestone 4 scores from the queue.
Writing S3 here means the raw event is stored even before the scorer exists. The alternative
is a second consumer, which needs a second queue or a fan-out. One function doing both keeps
the milestone small. The failure window is documented above.

**Container image, not a zip or a layer.** A layer still has to fit the unpacked size limit
with the function, and the compressed pyarrow package is already over 50 MB. The image was
not built here.

---

## 3. Likely interview questions

**Q1. What happens if the client retries after a timeout?**
If the first attempt marked the event accepted, the retry returns 200 and `duplicate: true`,
and SQS gets no second message. If the first attempt reserved the key and crashed before
marking it accepted, the retry writes S3 again to the same key and sends another queue
message. The scorer has to ignore the second copy by event id.

**Q2. Why is the partition date the ingest date?**
The public file has no calendar timestamp. Using the ingest clock gives Athena a date
partition that matches when the platform received the event. `time_seconds` is still stored
on the row for the time-ordered training split.

**Q3. Why provisioned DynamoDB?**
On-demand billing comes out of the promotional credits from the first request. Provisioned
capacity has an always-free allowance of 25 read and 25 write units. These tables use a
small fixed capacity inside that allowance.

**Q4. Why not put the Lambda in a VPC?**
Nothing it calls is inside a VPC. A VPC would require a NAT gateway to reach SQS, S3, and
DynamoDB, and a NAT gateway bills by the hour. The brief rules that out.
