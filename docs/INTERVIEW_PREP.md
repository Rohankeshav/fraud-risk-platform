# Interview prep

This project is a portfolio system for scoring card-transaction events per tenant. It is not
a production fraud service, and it has no customers.

## Resume bullets

Use these only as descriptions of what the repository contains. Do not add a latency,
precision, throughput, or cost number until `docs/RESULTS.md` has a measured value.

- Built a seeded replay of the ULB credit-card fraud dataset with synthetic tenant ids and
  stable event ids, and kept the dataset out of git under its DbCL license.
- Designed ingest so a retried event id is accepted once, with the raw event stored as
  partitioned Parquet and a copy queued for scoring.
- Trained a rules baseline, logistic regression, and gradient boosting on a time-ordered
  split, with the decision threshold chosen on a later validation slice.
- Scored events with the same feature function used in training, and stored the score,
  decision, and reasons for the owning tenant.
- Declared the AWS path in Terraform, including a spend budget, provisioned DynamoDB
  tables, and a disabled daily offline schedule. The stack was validated locally and was
  not deployed from the environment that wrote it.

## What not to claim

- Do not quote 0.172% as a fraud rate this repository measured. That figure is the dataset
  authors' published description.
- Do not say the API, the model, or the dashboard ran on AWS.
- Do not interpret `V1`..`V28`.
- Do not say duplicates were ignored in a load test. That count was not measured.

## Questions worth rehearsing

The walkthrough for each milestone ends with likely questions. Start with M3's split and
threshold questions, M2's retry window, and M4's shared feature function.
