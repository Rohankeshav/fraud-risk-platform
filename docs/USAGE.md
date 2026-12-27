# Usage (milestones 1 and 2)

Python 3.12 and [uv](https://docs.astral.sh/uv/) are required. Terraform is required only for
the infrastructure check. No AWS account is required to run the Python commands or
`terraform validate`.

## Install and test

```bash
uv sync --all-groups
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

`uv sync` creates `.venv` and installs the locked dependencies from `uv.lock`.

## Profile and generate without the real dataset

`tests/fixtures/creditcard_tiny.csv` has four made-up rows in the ULB column layout. It is
not a sample of the Kaggle file.

```bash
uv run fraud-risk-profile --data tests/fixtures/creditcard_tiny.csv
uv run fraud-risk-profile --data tests/fixtures/creditcard_tiny.csv --json

uv run fraud-risk-generate \
  --data tests/fixtures/creditcard_tiny.csv \
  --limit 4 \
  --duplicate-rate 1 \
  --drift-after-fraction 0.5 \
  --seed 42
```

The generator writes newline-delimited JSON to stdout and a one-line count to stderr.
`--output events.ndjson` writes the JSON to a file instead. `--tenant` can be repeated to
replace the default tenant list:

```bash
uv run fraud-risk-generate \
  --data tests/fixtures/creditcard_tiny.csv \
  --tenant alpha --tenant beta \
  --output /tmp/events.ndjson
```

Defaults: seed `42`, duplicate rate `0` (no retries), drift fraction `1` (no shift), drift
shift `5`, tenants `tenant-north`, `tenant-south`, `tenant-east`.

## Download the real dataset

The file is about 150 MB uncompressed and about 69 MB as a zip. It is written to
`data/creditcard.csv`, which git ignores. Do not commit it.

Create a Kaggle API token at <https://www.kaggle.com/settings> and export one of these:

```bash
export KAGGLE_API_TOKEN=...          # preferred
# or
export KAGGLE_USERNAME=...
export KAGGLE_KEY=...
```

`.env.example` lists the same variables. The programs do not read `.env` by themselves. From
a shell you can `set -a && source .env && set +a`.

```bash
uv run fraud-risk-download
uv run fraud-risk-profile
uv run fraud-risk-generate --limit 20
```

`fraud-risk-download` does nothing if `data/creditcard.csv` is already there. `--force`
downloads it again. If you would rather not use the API, download `creditcard.csv` from
<https://www.kaggle.com/datasets/mlg-ulb/creditcardfraud> in a browser and save it at
`data/creditcard.csv`. The profile and the generator only need the file.

A missing token exits 2. A missing CSV exits 1. The message names the path to use.

## Ingestion checks without AWS

The ingest rules are covered by `uv run pytest`. There is no local HTTP server in this
milestone. A raw key is created with:

```bash
uv run fraud-risk-hash-key
```

The command prints the key and its SHA-256 hash. Store the hash. Do not commit the key.

The Lambda image is defined in `lambdas/Dockerfile`. Building it needs Docker, which was not
available when this milestone was written, so the image was not built:

```bash
docker build -f lambdas/Dockerfile -t p9-ingest .
```

## Train the offline model

Training needs `data/creditcard.csv`. The command writes `artifacts/`, which is git-ignored.
Metrics in the model card describe that file. They were not computed for the ULB dataset in
the environment that added this command.

```bash
uv run fraud-risk-train
```

## Scoring locally

Scoring in AWS needs the deployed queue, the model object, and the decisions table. None of
that was deployed. The unit tests train a synthetic model and score events in process:

```bash
uv run pytest tests/test_scoring.py
```

## Offline comparison

```bash
uv run python -m fraud_risk.offline.compare
```

This prints that the Athena comparison was not run. Do not treat a local file size as bytes
scanned.

## Terraform

From `infra/terraform`:

```bash
terraform init -backend=false
terraform validate
```

`init` downloads the AWS provider. It does not need AWS credentials. `validate` checks the
configuration. It does not create a budget.

To create the budget yourself, copy the example variables, set your own email, and plan
before you apply. `terraform.tfvars` and `terraform.tfstate` are git-ignored. Do not commit
them.

```bash
cp terraform.tfvars.example terraform.tfvars
terraform plan -var-file=terraform.tfvars
terraform apply -var-file=terraform.tfvars
```

AWS emails `budget_notification_email` a confirmation link. No alert arrives until that link
is opened.

This repository's milestone 1 review did not run `apply`. A `plan` attempted without
credentials failed with `No valid credential sources found` and wrote no state.

### Teardown

```bash
terraform destroy -var-file=terraform.tfvars
```

That deletes the budget this configuration created. It does not delete resources that were
created somewhere else.
