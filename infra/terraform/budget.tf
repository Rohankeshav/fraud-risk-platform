# Account-wide monthly cost budget for the promotional AWS account.
#
# This is the only AWS resource in milestone 1. It is not applied by the
# repository; `terraform validate` checks the configuration locally.
#
# Credits are excluded from the measured cost. On this account the bill can
# stay at 0 USD while promotional credits are consumed. Including credits
# (the provider default) would keep both alerts silent until the credits ran
# out. Excluding them makes 5 USD and 20 USD mean usage, which is what the
# credits pay for.
#
# The budget is not filtered to the project=p9 tag. A tag filter would ignore
# spend from a resource that was created without the tag, which is the spend
# this alert exists to catch. The tag is still applied, via default_tags, so
# later reports can group this project's resources.
#
# No budget action is attached. Actions can change IAM permissions, and AWS
# charges for action-enabled budgets after the first two. Email notification
# on this budget is free.
#
# Nothing in this configuration creates a NAT gateway, a load balancer, a
# virtual machine, a Kinesis/Firehose/MSK stream, Redshift, or a SageMaker
# endpoint. Later milestones must keep Lambda outside a VPC.

resource "aws_budgets_budget" "account" {
  name         = "p9-monthly-account-spend"
  budget_type  = "COST"
  limit_amount = tostring(local.high_alert_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  cost_types {
    include_credit = false
  }

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = local.low_alert_usd
    threshold_type             = "ABSOLUTE_VALUE"
    notification_type          = "ACTUAL"
    subscriber_email_addresses = [var.budget_notification_email]
  }

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = local.high_alert_usd
    threshold_type             = "ABSOLUTE_VALUE"
    notification_type          = "ACTUAL"
    subscriber_email_addresses = [var.budget_notification_email]
  }
}
