# Infrastructure (milestones 1 and 2)

Terraform configuration for the AWS budget, the `project=p9` tag, and the
milestone 2 ingest path: HTTP API, Lambda, SQS with a dead-letter queue,
two provisioned DynamoDB tables, and a private S3 bucket.

This directory was validated with `terraform init -backend=false` and
`terraform validate`. It was **not** applied. No image was pushed. Nothing
in these milestones was created in AWS.

## Why Terraform

The infrastructure is a small set of declarative resources. HCL keeps that
set readable next to the Python code without a second application runtime.
AWS CDK was the alternative: it would let the infrastructure live in Python,
which matches the rest of the repo, but the review surface would be the
generated CloudFormation template as well as the CDK program. For a budget
and a tag map, the HCL is the whole story.

## Cost rules encoded here

- One budget, two email notifications (above 5 USD and above 20 USD of actual
  monthly spend). Notifications on a budget are free. Budget actions are not
  used.
- `include_credit = false`, so promotional credits do not hide usage.
- No cost filter. Untagged spend still counts.
- Provider `default_tags` set `project=p9`, `environment`, and
  `managed_by=terraform` on every taggable resource.
- No NAT gateway, load balancer, always-on instance, Kinesis, Firehose, MSK,
  Redshift, or SageMaker endpoint.

## Commands

From this directory, with [Terraform](https://developer.hashicorp.com/terraform/install) installed:

```bash
terraform init -backend=false
terraform validate
```

Applying is a separate decision. Copy the example variables, set your own
email, then plan before apply. State is stored locally. Do not commit
`terraform.tfstate` or `terraform.tfvars`; both can identify the account.

```bash
cp terraform.tfvars.example terraform.tfvars
# edit budget_notification_email
terraform plan -var-file=terraform.tfvars
terraform apply -var-file=terraform.tfvars
```

AWS sends the notification address a confirmation message. The alerts stay
silent until that link is opened.

There is no remote backend yet. An S3 backend would be another billed
resource, and there is no shared state to protect until something is applied.

## Teardown

```bash
terraform destroy -var-file=terraform.tfvars
```

Destroy removes the budget. It does not touch resources that were created
outside this configuration.
