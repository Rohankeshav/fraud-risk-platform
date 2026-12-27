# M1 walkthrough: skeleton, dataset, event stream, budget

This document explains every file added in milestone 1, why it exists, and the alternative
that was not taken. Read it next to the code.

**What M1 delivers:** a Python package `fraud_risk` that can (1) download the ULB credit-card
CSV when Kaggle credentials are present, (2) report class imbalance and feature ranges, and
(3) replay the rows in time order as events with synthetic tenant ids and stable event ids.
Terraform declares one AWS budget and the `project=p9` tag. There is no API, no model, and
no deployed cloud resource.

---

## 1. File by file

### `pyproject.toml`

PEP 621 project file.

- **Runtime dependencies are only `pydantic` and `pandas`.** Pydantic is the schema. Pandas
  reads the CSV and computes the column summaries. boto3 and pyarrow are part of the later
  stack and are not imported yet, so they are not dependencies yet. An unused library is
  something extra to defend in a review.
- **`[project.scripts]`** installs three commands: `fraud-risk-download`, `fraud-risk-profile`,
  `fraud-risk-generate`. Each points at a `main` function.
- **`[dependency-groups] dev`** holds pytest and ruff. They are not needed to run the commands.
- **`[build-system]`** is hatchling. The package lives in `src/`, so it has to be installed
  (uv does that in editable mode) before `import fraud_risk` works. That stops a test from
  accidentally importing a different copy of the code because of the current directory.
- **Ruff** selects `E`, `F`, `I`, `UP`, `B`, and `SIM`: style and unused imports, import
  order, modern syntax, likely bugs, and simplifications. Line length is 100. Target is
  Python 3.12, which is also `requires-python`.
- **Pytest** looks in `tests/` and prints a short summary of skips and failures (`-ra`).

### `uv.lock` and `.python-version`

`uv.lock` pins every package and its hash, including pandas' own dependencies, so
`uv sync` reproduces the environment. `.python-version` tells uv to use Python 3.12.

### `.gitignore`

Ignores `data/` (the CSV is large and separately licensed), `.venv`, Python caches, `.env`,
Terraform's `.terraform/` directory, `*.tfstate`, and `*.tfvars`. The Terraform lock file
`.terraform.lock.hcl` is **not** ignored. It pins the provider the same way `uv.lock` pins
Python packages. State and tfvars are ignored because they can identify the AWS account and
can contain the notification email.

### `.env.example`

Names the environment variables without values: Kaggle token or username/key, AWS region,
budget email. The Python programs do not load this file. You export it yourself. That keeps
"where did this secret come from?" a one-step answer: the process environment.

### `LICENSE`

MIT for the code, copyright Rohan Keshav, 2026. The dataset keeps its own license. MIT does
not apply to `creditcard.csv`.

### `README.md`

What the project is, what milestone 1 actually did, how to run it, and an explicit statement
that AWS was not deployed and the Kaggle file was not downloaded in the environment that
opened the pull request.

### `src/fraud_risk/__init__.py`

Marks the package. It exposes `__version__` and does not re-export every type. Callers import
from the module that defines the thing, so the dependency arrow stays visible.

### `src/fraud_risk/schema.py`

The types the rest of milestone 1 passes around.

Column constants (`TIME_COLUMN`, `COMPONENT_COLUMNS`, `AMOUNT_COLUMN`, `LABEL_COLUMN`,
`DATASET_COLUMNS`) are the only list of the 31 published columns. The loader, the profile,
and the tests all use this tuple. `V1`..`V28` are built from `PCA_COMPONENT_COUNT` so the
number 28 is written once.

`DRIFT_COMPONENT_INDEX = 0` is V1. The comment says why: the drift injection needs one PCA
column, and V1 is not more meaningful than the others. It is a fixed choice, not a discovery.

`TransactionRow` is one file row:

- `source_row` is the 0-based position in the file, before the time sort.
- `time_seconds` is `Time`, and must be `>= 0` because the published column is seconds since
  the first transaction.
- `components` is a tuple of exactly 28 floats.
- `amount` must be `>= 0` on a real row. A drifted event is a different model and may carry
  the shifted amount; the dataset row itself may not be negative.
- `class_label` is 0 or 1.

`frozen=True` means a row cannot be patched in place. `extra="forbid"` means a surprise key
is an error. Both match the idea that a transaction is a value, not a bag of optional fields.

`FeatureRange` is min, max, mean, and sample standard deviation for one column. `std` is
`None` when fewer than two non-null values exist, because the sample divisor is `n - 1`.
`count` plus `missing` is the number of rows. `ClassBalance` holds the fraud count, the fraud
rate, and `legitimate_per_fraud`. That ratio is `None` when there are no fraud rows, rather
than zero or infinity. `DatasetProfile` pairs the balance with one range per feature column.
`Class` is not in the ranges. It is the label.

`StreamEvent` adds `event_id`, `tenant_id`, `is_duplicate`, `is_drifted`, and `drift_note`.
`class_label` is still present. The docstring says it is the historical label and not a
feature. The amount on an event is not forced to be `>= 0` by a second rule beyond whatever
the generator produced; the generator only adds a non-negative shift, so amounts stay
non-negative in practice.

### `src/fraud_risk/dataset.py`

Loading and the exploratory check.

`read_creditcard_csv` raises `FileNotFoundError` with the download command and the path
`data/creditcard.csv` if the file is absent. It reads the CSV with pandas, then
`_require_columns` demands the published set exactly: a missing column and an extra column
are both named in the error. An empty file (header only) is an error. A silent empty profile
would look like a successful run with a fraud rate of zero.

`profile_frame` / `profile_creditcard` build a `DatasetProfile`. For each of `Time`, `V1`..`V28`,
and `Amount`:

- Non-numeric text is an error.
- Missing cells are counted and excluded from min, max, mean, and std.
- A column with no numbers at all is an error.
- Standard deviation uses pandas' sample definition, `ddof=1`. One non-null value stores
  `std=None`. Two or more identical values store `0.0`. Those are different situations, so
  they are not both reported as zero.

`_class_balance` requires every `Class` value to be numeric 0 or 1. Fraud rate is
`fraud_count / row_count`. The ratio is `legitimate_count / fraud_count`, or `None` if the
denominator is zero.

`transactions_from_frame` walks `itertuples` rather than `iterrows`. `iterrows` builds a
Series per row, which dominates the runtime at 284,807 rows. `source_row` is the enumerate
index, so it matches file order even after a later sort. A missing cell raises `ValueError`
that includes the row number and the column name. A negative amount or a bad label raises
the same way, wrapped around Pydantic's `ValidationError`. The profile will still describe a
file that has a missing amount. The stream will not emit that file. Describing dirty data
and refusing to replay it are different jobs.

`format_profile` is the text table. Fractions in the table are rounded for display. `--json`
prints `model_dump_json`, which keeps the full float. The last line of the text report says
the components are anonymized PCA features and are not interpreted.

`main` is the `fraud-risk-profile` command. File and validation errors exit 1.

### `src/fraud_risk/download.py`

The Kaggle download. The HTTP call is `urllib`, not the `kaggle` package, so the request is
visible and there is no second CLI to install.

`resolve_kaggle_auth` checks, in order: `KAGGLE_API_TOKEN`, then `KAGGLE_USERNAME` together
with `KAGGLE_KEY`, then `~/.kaggle/kaggle.json`. A token wins when both a token and a key are
set. Tests pass their own `environ` mapping and a `kaggle_json` path that is not a real token
file, so they do not read the developer's environment or home directory. `KaggleAuth.token`
and `KaggleAuth.key` are `repr=False`, so printing the object does not print the secret.

`build_download_request` builds `GET https://www.kaggle.com/api/v1/datasets/download/mlg-ulb/creditcardfraud`
with `Authorization: Bearer ...` or HTTP Basic. It does not send the request. Tests check the
header without the network.

`download_to_file` streams the body to `name.part` and renames it only when the read
finishes. On any exception the partial file is deleted. An interrupted download cannot be
mistaken for a finished zip.

`describe_http_error` turns a status code into a sentence. It does not include the response
body. Kaggle's errors and redirects can contain signed URLs; the status is enough to tell a
bad token (401/403) from anything else.

`extract_creditcard_csv` opens the zip and copies the one member whose file name is
`creditcard.csv`. A member that is absolute or contains `..` is refused before it is
extracted. Zero members or two members named `creditcard.csv` are errors. A file that is not
a zip is an error that tells you to place the CSV by hand. The CSV also goes through a
`.part` rename.

`download_creditcard` returns `"present"` when the destination already exists and `--force`
was not passed. That return happens **before** credentials are read, so a file you downloaded
in the browser does not require a token. Otherwise it downloads into a temporary directory,
extracts, and lets the temp directory cleanup delete the zip. The function returns
`"downloaded"`.

`main` exits 2 on missing credentials, HTTP failure, or a bad zip. It exits 0 when the file
is already there or was just written.

### `src/fraud_risk/generate.py`

The seeded stream.

`EVENT_ID_NAMESPACE` is `uuid5(NAMESPACE_URL, "https://github.com/Rohankeshav/fraud-risk-platform/event")`.
It is a constant. Event ids do not depend on which machine generated them.
`event_id_for_source_row` is `uuid5` of that namespace and the decimal row number. The same
row always yields the same id. A random `uuid4` would make a retry look like a new event,
which would make the later idempotency test meaningless.

`iter_events`:

1. Validates the arguments. `duplicate_rate` and `drift_after_fraction` are in `[0, 1]`.
   `drift_shift` is finite and `>= 0`. `limit` is `>= 0` if set. Tenant ids are non-empty,
   unique, and contain no whitespace. `seed` must be an `int`. `bool` is rejected even though
   `bool` is a subclass of `int` in Python, because `True` as a seed is almost certainly a
   mistake.
2. Sorts by `(time_seconds, source_row)`. The second key makes ties explicit. The real file
   is already ordered by time; the sort is so a shuffled extract or a hand-edited fixture
   cannot change the rule.
3. Applies `limit` **after** the sort, to unique rows. Retries are extra, so the output can
   be longer than `limit`.
4. Draws `random.Random(seed).random()` once per unique row and emits a copy with
   `is_duplicate=True` when the draw is below `duplicate_rate`. The draw happens even when
   the rate is 0, so the number of RNG calls does not depend on the rate. The copy is
   `model_copy`. It shares the event id and the payload, including a drift shift if there
   was one. The retry is yielded immediately after the original: a retried request, not a
   second transaction later in the day.
5. Drift: a unique row at 0-based index `i` of `n` rows is drifted when `i / n >= drift_after_fraction`.
   Fraction `1` drifts nothing, because `i / n` is always below 1. Fraction `0` drifts every
   row. Fraction `0.5` drifts the second half of the time-ordered stream. The shift adds
   `drift_shift` to `components[0]` (V1) and to `Amount`. Other components, the label, the
   tenant, and the event id stay. `drift_note` records the shift, for example `V1+5; Amount+5`.

Tenant assignment is `tenant_ids[source_row % len(tenant_ids)]`. It does not use the seed and
does not use the position in the sorted stream. A row keeps its tenant if you change the
seed, the limit, or the drift fraction. The default names are `tenant-north`, `tenant-south`,
and `tenant-east`. They are not customer names.

The seed therefore controls only which rows are retried. That split is deliberate. An event
id that changed with the seed could not be used as an idempotency key across two runs. A
drift cutoff that changed with the seed would mix "which distribution shifted" with "which
retries were injected".

`main` loads the CSV, materializes the events, writes a count to stderr, then writes NDJSON.
Materializing means a failure during load does not leave a half-written output file. The
library function `iter_events` is still a generator; the CLI collects it. At the full dataset
size this holds the frame and the events in memory. 284,807 rows is the whole file and fits
on a laptop. A two-pass stream that never holds the events is the alternative if that stops
being true. The stderr `drifted=` count includes retries of drifted events, because those
events do carry the shifted payload.

### `infra/terraform/versions.tf`

Terraform `>= 1.5` and the AWS provider `>= 5.80, < 6`. The upper bound stays on 5.x so a
later 6.x release does not change the plan unannounced. The lock file pins 5.100.0, which is
the version `terraform init` selected when this milestone was validated. `terraform validate`
accepted the budget, `include_credit`, and the provider tag map against that provider. Apply
was not run, so AWS itself has not accepted the budget yet.

### `infra/terraform/variables.tf`

- `aws_region`, default `us-east-1`. The Budgets API lives in us-east-1. The AWS provider
  sends budget calls to that endpoint even when the provider region is something else.
  Defaulting to us-east-1 keeps the provider region and the budget endpoint the same until a
  later milestone has a reason to move.
- `environment`, default `dev`, restricted to lowercase letters, digits, and hyphens so the
  tag value stays a single token.
- `budget_notification_email`, no default. A plan cannot notify a placeholder address that
  happened to be in the example file. The validation checks that the value looks like an
  email. AWS still sends a confirmation link; the budget resource does not prove the inbox
  exists.

### `infra/terraform/locals.tf`

`common_tags` is `project=p9`, `environment`, and `managed_by=terraform`. `low_alert_usd` is
5 and `high_alert_usd` is 20. The numbers the milestone asked for are written once.

### `infra/terraform/providers.tf`

The AWS provider, with `default_tags` set to `common_tags`. A resource added in a later
milestone inherits `project=p9` without copying the map. The provider docs say a tag set on
the resource itself overwrites the same key from `default_tags`. Milestone 1 does not set a
second copy on the budget, so there is one map to edit.

### `infra/terraform/budget.tf`

The only AWS resource in the milestone: `aws_budgets_budget.account`, named
`p9-monthly-account-spend`.

- `budget_type = COST`, `time_unit = MONTHLY`, limit `20` USD. The limit matches the upper
  alert so the budget and the "above 20 USD" notification describe the same number.
- `cost_types.include_credit = false`. Every other cost-type flag stays at the provider
  default. Credits are the one change. On this promotional account, usage is paid with
  credits and the net invoice can be 0 USD. The provider default (`include_credit = true`)
  would measure that net invoice, and both alerts would stay quiet while the credits ran
  down. Excluding credits measures the usage the credits are paying for.
- Two notifications, both `ACTUAL`, both `ABSOLUTE_VALUE`, both `GREATER_THAN`. Thresholds
  are 5 and 20. There is no `GREATER_THAN_OR_EQUAL` in this resource, so the alert means
  "strictly above". A forecast notification was not added. A forecast warns earlier and also
  fires on a spike that never becomes the month's actual spend. The milestone asked for
  spend alerts, so the notifications are actual.
- The subscriber is the email variable. There is no SNS topic yet. SNS arrives with the
  monitoring milestone, and an SNS topic would be a second resource to create before the
  budget could notify anyone.
- No `cost_filter` and no `filter_expression`. The budget is the whole account. A filter of
  `TagKeyValue = project$p9` would show a quiet budget while an untagged resource spent the
  credits. The tag is still applied, so a later cost report can group this project's
  resources. The alert itself has to see everything.
- No budget action. Actions can attach and detach IAM policies. AWS's pricing page says
  notifications are free, and that action-enabled budgets cost money after the first two.
  Milestone 1 does not need an action, and it should not take one in order to "do more".

`time_period_start` is omitted. AWS then starts at the beginning of the current month and
the budget runs until it is destroyed. A hard-coded start date would be wrong a month later.

The header comment in the file also lists what this configuration does **not** create: a NAT
gateway, a load balancer, a virtual machine, Kinesis, Firehose, MSK, Redshift, or a SageMaker
endpoint. Lambda, later, stays out of a VPC, which is why there is no VPC and therefore no
NAT gateway to "just add".

### `infra/terraform/outputs.tf`

The budget name, the two thresholds, the tag map, and the region. The thresholds and the
tags come from locals, so they are known without calling AWS. The budget name comes from the
resource.

### `infra/terraform/terraform.tfvars.example`

A copy-paste starting point with `you@example.com`. The real `terraform.tfvars` is
git-ignored. The example is not named `*.tfvars`, so the ignore rule does not hide it.

### `infra/terraform/.terraform.lock.hcl`

Provider hashes for `hashicorp/aws` 5.100.0. Commit it. Do not commit the `.terraform/`
directory next to it; that directory is the downloaded provider binary.

### `infra/terraform/README.md`

The apply and destroy commands, the reason Terraform was chosen, and the same "not applied"
statement as the root README. It lives next to the `.tf` files so it is visible from that
directory.

### `tests/fixtures/creditcard_tiny.csv` and `tests/fixtures/README.md`

Four rows, written by hand, with the 31 ULB columns. Times are `10, 0, 5, 5` so a test can
see the time sort. One row is fraud. Amounts are `10, 30, 20, 0`. `V1` is `1, 3, 2, 0` and
every other component is 0. The README in the same folder says these are not real
transactions and not a subset of the Kaggle file. DbCL would allow a small redistributed
extract with attribution. This repo still does not do that: the brief says not to commit the
dataset, and a synthetic file cannot be confused with cardholder data.

### `tests/test_schema.py`

Accepts a valid row. Rejects the wrong component count, a negative amount, a negative time,
a negative source row, a label of 2, and an unknown field. Checks that a row is frozen.
Round-trips a `StreamEvent` through JSON and checks the label is stored as `class_label`.

### `tests/test_dataset.py`

Profiles the fixture and compares mean and sample standard deviation with the standard-library
`statistics` module, so the test is not "pandas agrees with pandas". Covers file order,
a missing file message, extra and missing columns, a header-only file, a missing amount
(counted in the profile, rejected by the stream, and `std is None` on the one remaining
amount), a file with no fraud (ratio is `None`), a non-binary label, a negative amount, and
the CLI's JSON output and exit code 1.

### `tests/test_download.py`

No network. Covers token-over-key precedence, the Basic header, `kaggle.json`, a missing and
a broken credentials file, `repr` hiding the key, zip extraction, zip-slip, duplicate
members, a missing member, a non-zip, "file already present" without credentials, `--force`
without credentials leaving the file untouched, deletion of a `.part` file when the read
fails, and an HTTP 401 mapped to `DatasetDownloadError` whose message does not contain the
token. The CLI tests cover exit code 2 and the "already present" message.

### `tests/test_generate.py`

Time order on the fixture is source rows `1, 2, 3, 0`. Tenants follow `source_row % n` for
both the default three tenants and a two-tenant list. Event ids match
`event_id_for_source_row` and do not change when the seed changes. The same seed repeats the
same retries; seeds 42 and 7 at duplicate rate 0.5 do not. Duplicate rate 1 doubles the
stream and each pair shares an id and a payload. Drift fraction 0.5 shifts only the second
half, leaves the label and the id alone, and shifts only V1 and Amount. Drift fraction 0
with retries repeats the shifted payload. `limit=2` keeps the two earliest rows. Invalid
arguments raise `ValueError`. The CLI writes four NDJSON lines for two rows at duplicate
rate 1 and prints the count on stderr.

### `tests/test_repo_guardrails.py`

Reads `.gitignore` and the Terraform files as text. Requires `data/`, `.env`, `.terraform/`,
and `*.tfstate` to be ignored. Requires the budget resource, `include_credit = false`, and
the 5 USD / 20 USD / `project=p9` literals. Rejects a `resource` block for a NAT gateway, a
load balancer, an instance, Kinesis, Firehose, MSK, Redshift, or a SageMaker endpoint. The
test looks for the resource block, so the comment in `budget.tf` that tells you not to add
those resources does not fail the test.

### `docs/USAGE.md`

The commands in this walkthrough, in one place.

---

## 2. What was run, and what was not

Checked while preparing the milestone 1 pull request:

| Check | Result |
|---|---|
| `uv run pytest` | 53 passed |
| `uv run ruff check .` and `ruff format --check` | passed |
| `terraform init -backend=false` and `terraform validate` | passed; provider `hashicorp/aws` 5.100.0; Terraform 1.10.5 |
| `terraform plan` with no credentials | failed: `No valid credential sources found`. No `terraform.tfstate` was written |
| `terraform apply` | not run |
| `fraud-risk-download` | exit 2, no Kaggle credentials, no file written |
| `fraud-risk-profile` and `fraud-risk-generate` | run on `tests/fixtures/creditcard_tiny.csv` only |

The authors of the dataset report 284,807 transactions, 492 frauds, and a fraud rate of
0.172%, over two days in September 2013. Those numbers were **not** recomputed here. After
you place `data/creditcard.csv`, `uv run fraud-risk-profile` is the measurement.

AWS's pricing page says budget notifications are free and that budget actions are billed
after the first two action-enabled budgets. No budget was created, so this account has no
measured credit cost for milestone 1. Do not describe that as a Cost Explorer result.

---

## 3. Likely interview questions

**Q1. Why is accuracy a bad way to talk about this file?**
The authors' fraud rate is 0.172%. A classifier that says "legitimate" for every row is
about 99.8% accurate and catches no fraud. Milestone 1 only measures the imbalance
(`fraud_rate` and `legitimate_per_fraud`). The model milestone is where precision, recall,
and PR-AUC belong. Accuracy is the wrong headline once you have seen this profile.

**Q2. Why do you refuse to explain what V1 means?**
The published features are principal components, and the original card fields were not
released. Anything I said about "V14 looks like a country" would be invented. The code treats
`components` as 28 anonymous floats. Drift shifts V1 because it is index 0, and the drift
note says that, not because V1 was found to be important.

**Q3. Why is the event id a UUID5 of the row number?**
Ingestion has to treat a retry as the same event. UUID5 is deterministic: same namespace,
same row, same id, on any machine. UUID4 would assign a new id on every run, so the retry
test would not be a retry. The seed is not an input to the id. The seed only chooses which
rows get a second copy. The tenant is also not in the id. Two tenants do not replay the same
source row under this generator; each source row has one tenant.

**Q4. Why assign tenants with `source_row % n` instead of a random draw?**
It is deterministic, it does not consume the seed, and it stays balanced because source rows
are `0 .. n-1`. A random assignment would mix tenant placement with the retry seed. A hash
of the row would also be stable, and modulo is easier to compute by hand in a review. These
ids are not merchants. The README says they are synthetic.

**Q5. What is the difference between a duplicate and a drifted event?**
A duplicate is a second delivery of the same event: same `event_id`, same payload,
`is_duplicate=True`. That is the case the idempotency key has to collapse. A drifted event
is a different payload on purpose: V1 and Amount moved by a constant, the label did not, and
the event id is still the id of the source row. Drift is how a later check will see "the
recent distribution is not the training distribution". Changing the label as well would make
that check look at a different problem (label noise) at the same time.

**Q6. Why exclude credits from the budget, and why not filter on the project tag?**
This account pays with promotional credits. If the budget includes credits, the measured
cost can sit at 0 USD until the credits are gone, and a 5 USD alert never fires. Excluding
credits makes 5 USD and 20 USD mean usage. A tag filter would do the opposite of what a
safety budget is for: spend without the `project=p9` tag would be invisible. The tag is
still on every resource, through `default_tags`, so you can group costs later. The alert is
account-wide so a forgotten resource is still counted.

**Q7. Why Terraform instead of CDK?**
The AWS surface in this milestone is one budget and a tag map. HCL shows that directly.
CDK in Python would match the rest of the repo, which is a real advantage, and it would
also generate a CloudFormation template that has to be read to know what was actually
created. For this size, one language is not worth a second generated artifact. If the
infrastructure grows into many computed resources, CDK is the alternative to reopen.

**Q8. Why is the dataset not in the repository, and why is the fixture synthetic?**
The CSV is about 150 MB, its license is DbCL rather than MIT, and downloading it needs a
Kaggle account. The brief says not to commit it. A four-row extract of the real file would
still be a redistribution and would still teach the tests nothing that synthetic numbers
do not teach. The fixture's times are out of order specifically so the sort is visible.
The profile test compares against `statistics.stdev`, not against a pasted pandas output.

**Q9. Why can the profile accept a missing amount when the generator cannot?**
The profile's job is to tell you the file is dirty, including how many cells are missing.
The generator's job is to emit events a later scorer could see. Dropping bad rows inside
the generator would change the row count without a line you can point at. Failing with the
row number makes the data problem the caller's problem. You can still profile a file you
are not willing to replay.

**Q10. What did you deliberately not create?**
No NAT gateway, no load balancer, no always-on EC2, no Kinesis, Firehose, MSK, or Redshift,
and no SageMaker endpoint. Those are either outside the free plan or they bill while they
exist. The budget is the first resource so that whatever comes next is created only after
the alert is in the same configuration. It was not applied in this environment. Saying "the
budget is live" would be false. `terraform validate` and a failed `plan` are what happened.
