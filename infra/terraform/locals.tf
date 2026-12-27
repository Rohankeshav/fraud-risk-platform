locals {
  # One tag map for the whole project. Later resources inherit it through
  # the provider default_tags block. "project" stays "p9" so a budget or a
  # cost report can find everything this repo creates.
  common_tags = {
    project     = "p9"
    environment = var.environment
    managed_by  = "terraform"
  }

  # Actual monthly account spend (credits excluded) above which AWS sends mail.
  # The budget limit is the higher number, so both alerts sit inside the budget.
  low_alert_usd  = 5
  high_alert_usd = 20
}
