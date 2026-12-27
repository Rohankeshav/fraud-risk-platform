# M7 walkthrough: CI and measurements

Milestone 7 adds GitHub Actions for lint and tests, a manual deploy workflow that assumes an
AWS role through OIDC, and a load-test command that talks to a deployed API.

**The deploy workflow was not run. The load test was not run against an API.** No throughput,
latency percentile, duplicate count, Athena saving, or credit cost was measured.
`docs/RESULTS.md` records that.

## Files

- `.github/workflows/ci.yml` runs ruff and pytest on pull requests and on `main`.
- `.github/workflows/deploy.yml` is `workflow_dispatch` only. It requests an OIDC token and
  assumes `vars.AWS_DEPLOY_ROLE_ARN`. It does not read an AWS access key.
- `infra/terraform/oidc.tf` declares the GitHub OIDC provider and the deploy role. The
  thumbprint default is a placeholder and must be replaced with GitHub's current value
  before apply. The role is attached to `PowerUserAccess` so the first deploy can create
  the resources in this repo. That is broader than the runtime Lambda roles.
- `src/fraud_risk/loadtest.py` posts each NDJSON event and prints throughput and
  p50/p95/p99. Without `--api-url`, `--api-key`, and `--events` it exits 2 and prints no
  percentile.
- `docs/RESULTS.md` is the table those measurements go into.

## Interview questions

**Q1. Why OIDC instead of an access key in GitHub?**
A stored key stays valid until it is rotated. OIDC gives the workflow a short-lived role
session, and the trust policy limits that session to this repository.

**Q2. Why is the deploy workflow manual?**
An automatic deploy on every push would create billed resources before the budget email and
the image URI are confirmed. The workflow waits for a person to start it.

**Q3. Why are the result cells empty?**
A percentile from a unit test is not the deployed path. The table stays empty until the
deployed run records region, data size, and settings next to the number.
