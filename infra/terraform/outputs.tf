output "budget_name" {
  description = "Name of the monthly account spend budget."
  value       = aws_budgets_budget.account.name
}

output "budget_alert_thresholds_usd" {
  description = "Actual-spend alerts, in USD. Each fires when monthly cost goes above that amount. Credits are not included in the cost."
  value       = [local.low_alert_usd, local.high_alert_usd]
}

output "required_tags" {
  description = "Tags applied to every resource through the provider default_tags block."
  value       = local.common_tags
}

output "aws_region" {
  description = "Region configured on the AWS provider."
  value       = var.aws_region
}
