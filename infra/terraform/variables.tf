variable "aws_region" {
  description = "Region passed to the AWS provider. The Budgets API is served from us-east-1; the provider calls that endpoint for aws_budgets_budget regardless of this value. us-east-1 is the default so the skeleton matches that API."
  type        = string
  default     = "us-east-1"

  validation {
    condition     = length(var.aws_region) > 0
    error_message = "aws_region must not be empty."
  }
}

variable "environment" {
  description = "Value of the environment tag on every resource. This skeleton is for a personal portfolio account, so the default is dev."
  type        = string
  default     = "dev"

  validation {
    condition     = can(regex("^[a-z0-9-]+$", var.environment))
    error_message = "environment must be lowercase letters, digits, and hyphens."
  }
}

variable "budget_notification_email" {
  description = "Inbox that receives the spend alerts. AWS emails a confirmation link to this address; no alert is delivered until that link is opened. There is no default, so a plan cannot silently notify a placeholder address."
  type        = string

  validation {
    condition     = can(regex("^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$", var.budget_notification_email))
    error_message = "budget_notification_email must look like an email address."
  }
}
