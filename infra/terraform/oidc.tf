# GitHub Actions deploy role. No AWS access key is stored in GitHub.
#
# The thumbprint is the one GitHub has published for
# token.actions.githubusercontent.com. Confirm it before the first apply.
# This role was not created in AWS from this repository.

variable "github_repository" {
  description = "GitHub repository allowed to assume the deploy role, as owner/name."
  type        = string
  default     = "Rohankeshav/fraud-risk-platform"
}

resource "aws_iam_openid_connect_provider" "github" {
  url             = "https://token.actions.githubusercontent.com"
  client_id_list  = ["sts.amazonaws.com"]
  thumbprint_list = [var.github_oidc_thumbprint]
}

variable "github_oidc_thumbprint" {
  description = "SHA-1 thumbprint of the GitHub OIDC certificate. Confirm the current value before apply. The default is a placeholder so validate can run."
  type        = string
  default     = "0000000000000000000000000000000000000000"

  validation {
    condition     = can(regex("^[0-9a-f]{40}$", var.github_oidc_thumbprint))
    error_message = "github_oidc_thumbprint must be 40 lowercase hex characters."
  }
}

resource "aws_iam_role" "github_deploy" {
  name = "p9-github-deploy"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = "sts:AssumeRoleWithWebIdentity"
        Principal = {
          Federated = aws_iam_openid_connect_provider.github.arn
        }
        Condition = {
          StringEquals = {
            "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
          }
          StringLike = {
            "token.actions.githubusercontent.com:sub" = "repo:${var.github_repository}:*"
          }
        }
      }
    ]
  })
}

resource "aws_iam_role_policy_attachment" "github_deploy" {
  role       = aws_iam_role.github_deploy.name
  policy_arn = "arn:aws:iam::aws:policy/PowerUserAccess"
}
