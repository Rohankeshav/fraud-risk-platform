# fraud-risk-platform

Card transactions are scored for fraud risk, per tenant, and every decision is stored with the
reasons behind it. Events arrive through an ingest API, a queue hands them to a scorer, and the
owning tenant can read the decision. Offline jobs catalog the raw events, rebuild features, and
retrain. Each tenant has its own threshold and amount rule.

The code for that path is in this repository. It has not been deployed to AWS, and the ULB
dataset has not been downloaded in the environment that wrote it. Measured results are listed
as not measured in [docs/RESULTS.md](docs/RESULTS.md).

This is a portfolio project. It is not a production fraud system, and it has no real customers.
Tenant ids, injected retries, and injected drift are synthetic.

**Nothing in this repository was deployed to AWS.** The environment used for this work had
no AWS credentials and no Docker. `terraform validate` succeeded. The Lambda image was not
built or pushed, and `terraform apply` was not run.

**The Kaggle file was not downloaded here.** There were no Kaggle credentials. The loader,
profile, and generator were run on a four-row synthetic fixture. They read
`data/creditcard.csv` once that file is in place.

## Quick start

```bash
uv sync --all-groups
uv run pytest && uv run ruff check .

# Works with no dataset and no cloud account:
uv run fraud-risk-profile --data tests/fixtures/creditcard_tiny.csv
uv run fraud-risk-generate --data tests/fixtures/creditcard_tiny.csv --limit 4

# Real file, after you download it (see docs/USAGE.md):
uv run fraud-risk-download
uv run fraud-risk-profile
```

Commands are in [docs/USAGE.md](docs/USAGE.md). Each milestone has a walkthrough in `docs/`.
Resume bullets that avoid unmeasured numbers are in [docs/INTERVIEW_PREP.md](docs/INTERVIEW_PREP.md).
Open `dashboard/index.html` locally to look up one decision after an API exists.

## Architecture

```mermaid
flowchart LR
    G["seeded event stream"] --> API["HTTP API POST /events"]
    API --> I["ingest Lambda"]
    I --> S3["S3 raw Parquet"]
    I --> Q["SQS and dead-letter queue"]
    Q --> SC["scoring Lambda"]
    SC --> DDB["DynamoDB decisions"]
    R["GET /decisions/id"] --> DDB
    S3 --> GLUE["Glue crawler"]
    GLUE --> ATH["Athena"]
    ATH --> SFN["Step Functions daily run"]
    SFN --> TR["retrain"]
```

1. **One schema for a row and for an event.** `TransactionRow` is a dataset row.
   `StreamEvent` is that row plus a tenant, an event id, and flags for a retry or a feature
   shift. `class_label` is the historical label. It is not a model feature.
2. **The profile describes the file; the stream refuses a broken row.** Missing amounts show
   up in the profile. The generator will not drop them quietly, because a later metric would
   then depend on an invisible filter.
3. **The stream is deterministic.** Rows are sorted by `Time`, then by their original row
   number. The event id is a UUID5 of that row number, so a retry reuses it. The tenant is
   `source_row % number of tenants`. The seed chooses which rows are retried and nothing else.
4. **The budget is still the spend alert.** It fires when account spend, with promotional
   credits excluded, goes above 5 USD and above 20 USD. Every taggable resource inherits
   `project=p9`. Nothing in this configuration was created in AWS from this environment.
5. **Ingest accepts an event once.** `POST /events` checks the tenant's hashed API key,
   reserves `tenant_id` plus `event_id`, writes one Parquet object, and sends one SQS
   message. A retry returns `duplicate: true` and does not enqueue again. The HTTP API,
   tables, bucket, and queues are declared in Terraform and were not deployed.

## What was checked here

| Check | Result in this environment |
|---|---|
| `uv run pytest` | 89 passed |
| `uv run ruff check .` | passed |
| `terraform validate` | passed, AWS provider 5.100.0, Terraform 1.10.5 |
| `terraform plan` / `apply` | not applied; no credentials; no state file |
| Lambda image | not built; Docker was not installed |
| Kaggle download | not run; `fraud-risk-download` exited 2 because no credentials were set |
| Profile of the real 284,807-row file | not computed; the command above profiles the synthetic fixture |

The dataset authors report 284,807 transactions and 492 frauds (0.172%). That figure is theirs.
`fraud-risk-profile` recomputes it from `data/creditcard.csv` when you have the file. Do not
quote 0.172% as a number this repository measured until you have run the profile.

## Tech stack

Python 3.12 · uv · Pydantic v2 · pandas · pyarrow · boto3 · scikit-learn · pytest · ruff ·
Terraform · GitHub Actions

## Milestones

| | Scope | Walkthrough |
|---|---|---|
| M1 | Skeleton, dataset download and license, class imbalance and feature ranges, seeded event stream, AWS budget and tags | [M1](docs/WALKTHROUGH_M1.md) |
| M2 | HTTP API, validation, tenant auth, idempotency, SQS and a dead-letter queue, raw events as partitioned Parquet on S3 | [M2](docs/WALKTHROUGH_M2.md) |
| M3 | Time-based train/test split, rules baseline, logistic regression and a tree model, precision, recall, PR-AUC, model card | [M3](docs/WALKTHROUGH_M3.md) |
| M4 | Online scoring in Lambda, same features as training, decision stored in DynamoDB, read API, latency | [M4](docs/WALKTHROUGH_M4.md) |
| M5 | Glue crawler, Athena, Step Functions, EventBridge schedule, partition and Parquet comparison | [M5](docs/WALKTHROUGH_M5.md) |
| M6 | Per-tenant rules, drift check, CloudWatch, X-Ray, SNS. Bedrock explanations only if added, and only for flagged events | [M6](docs/WALKTHROUGH_M6.md) |
| M7 | GitHub Actions lint, tests, and OIDC deploy; load test; measured cost | [M7](docs/WALKTHROUGH_M7.md) |
| M8 | Dashboard, architecture diagram, results table of measured numbers, teardown notes, interview prep | [M8](docs/WALKTHROUGH_M8.md) |

## Layout

```
src/fraud_risk/schema.py          TransactionRow, StreamEvent, profile models
src/fraud_risk/dataset.py         CSV loader, class balance, feature ranges
src/fraud_risk/download.py        Kaggle download; credentials stay out of git
src/fraud_risk/generate.py        Seeded time-ordered event stream
src/fraud_risk/auth.py            SHA-256 tenant API keys
src/fraud_risk/ingest/            Validate, dedupe, Parquet object, SQS message
lambdas/Dockerfile                Container image for the ingest function
infra/terraform/                  Budget, tags, and the milestone 2 resources
tests/fixtures/creditcard_tiny.csv   Four synthetic rows, not a slice of the Kaggle file
docs/USAGE.md                     Commands
docs/WALKTHROUGH_M1.md            Every file, alternatives, interview questions
```

## Data and license

Code is MIT-licensed (see `LICENSE`). The dataset is not covered by that license and is not in
git.

- **Source:** [Credit Card Fraud Detection](https://www.kaggle.com/datasets/mlg-ulb/creditcardfraud),
  Machine Learning Group of ULB (Université Libre de Bruxelles) and Worldline.
- **Citation:** Andrea Dal Pozzolo, Olivier Caelen, Reid A. Johnson and Gianluca Bontempi.
  *Calibrating Probability with Undersampling for Unbalanced Classification.* IEEE Symposium
  Series on Computational Intelligence, 2015.
- **What it is:** 284,807 card transactions by European cardholders over two days in September
  2013. The authors report 492 frauds. `Time` is seconds since the first transaction.
  `V1`..`V28` are anonymized principal components; the original features were not published.
  `Amount` is the transaction amount. `Class` is 1 for fraud and 0 otherwise.
- **License:** Database Contents License (DbCL) v1.0,
  <https://opendatacommons.org/licenses/dbcl/1-0/>. Kaggle is the distribution used here.
  This repo does not redistribute the file.
- **Do not interpret `V1`..`V28`.** A component shifting is a numerical fact, not a story
  about a merchant, a country, or a cardholder.
- **No personal data is added.** Tenant ids (`tenant-north`, `tenant-south`, `tenant-east`
  by default) are labels for a multi-tenant demo. Injected duplicates and drift are optional
  and off unless you set the flags.

`data/` is git-ignored. So are `.env`, Terraform variable files, and Terraform state.

## AWS budget and tags

Declared in `infra/terraform`, and not created by this pull request:

- One monthly cost budget, `p9-monthly-account-spend`, limit 20 USD.
- Email when actual spend goes **above 5 USD**, and again when it goes **above 20 USD**.
  `GREATER_THAN` is the operator AWS Budgets provides, so the alert is "above", not "equal to".
- Credits are excluded (`include_credit = false`). On a promotional account the invoice can
  stay at 0 USD while credits are consumed. The provider default includes credits, which would
  hide that usage. The pricing page says budget email notifications are free; budget actions
  are not used, because they can change IAM and are billed after the first two action-enabled
  budgets. That pricing statement is from AWS's pricing page, not from a bill we observed.
- The budget watches the whole account. A filter on `project=p9` would ignore a resource that
  forgot the tag, which is the spend the alert is there to catch.
- Provider `default_tags` set `project=p9`, `environment` (default `dev`), and
  `managed_by=terraform`.

Region default is `us-east-1`. The Budgets API is in that region; the provider sends the
budget call there even if the provider region changes later.

There is no NAT gateway, load balancer, always-on instance, Kinesis stream, Firehose, MSK,
Redshift, or SageMaker endpoint. The Lambda functions stay outside a VPC. DynamoDB tables
use provisioned capacity so they can stay inside the always-free allowance.

### Teardown

After you apply it yourself:

```bash
cd infra/terraform
terraform destroy -var-file=terraform.tfvars
```

Destroy removes the resources this configuration created, including the budget. It does not
remove anything created outside Terraform. Empty the events bucket first if destroy reports
that the bucket is not empty.
Details and the apply steps are in [infra/terraform/README.md](infra/terraform/README.md).

## Design choices

The short version is here. The alternatives are written out in the walkthrough.

- **Terraform, not CDK.** The infrastructure is a budget and a tag map. HCL is the whole
  artifact. CDK would also work, and would keep one language, but then the thing under review
  is both the program and the CloudFormation it generates.
- **Pandas for the CSV.** The profile is a column summary, and later feature code will use
  the same tables. The standard-library `csv` module would be enough for milestone 1 and would
  install less.
- **Event ids are UUID5 of the source row, not random UUIDs.** A retry has to be recognizable.
  The seed does not change the id.
- **Drift is a position in the stream, not a coin flip.** `index / n >= drift_after_fraction`
  shifts V1 and Amount by a constant. The label stays. V1 is the first component, not a feature
  with a known meaning.
- **Tests never need Kaggle or AWS.** The fixture is synthetic. Download failures are tested
  with local zips and a fake HTTP response.
