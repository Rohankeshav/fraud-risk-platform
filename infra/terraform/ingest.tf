# Milestone 2 ingestion resources.
#
# The ingest function is a container image because pyarrow does not fit in a
# Lambda zip under the direct-upload limit. It is not placed in a VPC, so this
# configuration creates no NAT gateway.
#
# DynamoDB tables use provisioned capacity. On-demand mode is billed from
# credits; provisioned capacity stays inside the always-free allowance when
# the totals stay at or below 25 read and 25 write units. These two tables
# use 2 + 2 read units and 2 + 2 write units.
#
# The queue has no consumer in this milestone. Milestone 4 attaches the
# scoring function. Messages are retained for 4 days, the SQS default.
#
# Nothing here is applied until AWS credentials exist and an image has been
# pushed. See docs/USAGE.md.

variable "lambda_image_uri" {
  description = "ECR image URI for the ingest function, including the tag. The default is a placeholder so terraform validate can run before an image exists. Replace it before apply. This repository has not pushed an image."
  type        = string
  default     = "000000000000.dkr.ecr.us-east-1.amazonaws.com/p9-ingest:not-pushed"
}

data "aws_caller_identity" "current" {}

resource "aws_s3_bucket" "events" {
  bucket = "p9-fraud-events-${data.aws_caller_identity.current.account_id}-${var.aws_region}"
}

resource "aws_s3_bucket_public_access_block" "events" {
  bucket                  = aws_s3_bucket.events.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "events" {
  bucket = aws_s3_bucket.events.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_ownership_controls" "events" {
  bucket = aws_s3_bucket.events.id

  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_dynamodb_table" "tenants" {
  name         = "p9-tenants"
  billing_mode = "PROVISIONED"
  hash_key     = "tenant_id"

  read_capacity  = 2
  write_capacity = 2

  attribute {
    name = "tenant_id"
    type = "S"
  }
}

resource "aws_dynamodb_table" "idempotency" {
  name         = "p9-idempotency"
  billing_mode = "PROVISIONED"
  hash_key     = "idempotency_key"

  read_capacity  = 2
  write_capacity = 2

  attribute {
    name = "idempotency_key"
    type = "S"
  }
}

resource "aws_sqs_queue" "events_dlq" {
  name                      = "p9-events-dlq"
  message_retention_seconds = 1209600
}

resource "aws_sqs_queue" "events" {
  name                       = "p9-events"
  visibility_timeout_seconds = 60
  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.events_dlq.arn
    maxReceiveCount     = 5
  })
}

resource "aws_iam_role" "ingest" {
  name = "p9-ingest"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Action    = "sts:AssumeRole"
        Effect    = "Allow"
        Principal = { Service = "lambda.amazonaws.com" }
      }
    ]
  })
}

resource "aws_iam_role_policy" "ingest" {
  name = "p9-ingest"
  role = aws_iam_role.ingest.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["dynamodb:GetItem"]
        Resource = aws_dynamodb_table.tenants.arn
      },
      {
        Effect = "Allow"
        Action = [
          "dynamodb:GetItem",
          "dynamodb:PutItem",
          "dynamodb:UpdateItem",
        ]
        Resource = aws_dynamodb_table.idempotency.arn
      },
      {
        Effect   = "Allow"
        Action   = ["s3:PutObject"]
        Resource = "${aws_s3_bucket.events.arn}/raw/*"
      },
      {
        Effect   = "Allow"
        Action   = ["sqs:SendMessage"]
        Resource = aws_sqs_queue.events.arn
      },
      {
        Effect = "Allow"
        Action = [
          "logs:CreateLogGroup",
          "logs:CreateLogStream",
          "logs:PutLogEvents",
        ]
        Resource = "arn:aws:logs:${var.aws_region}:${data.aws_caller_identity.current.account_id}:*"
      },
      {
        Effect = "Allow"
        Action = [
          "xray:PutTraceSegments",
          "xray:PutTelemetryRecords",
        ]
        Resource = "*"
      },
    ]
  })
}

resource "aws_lambda_function" "ingest" {
  function_name = "p9-ingest"
  role          = aws_iam_role.ingest.arn
  package_type  = "Image"
  image_uri     = var.lambda_image_uri
  timeout       = 15
  memory_size   = 512

  tracing_config {
    mode = "Active"
  }

  image_config {
    command = ["fraud_risk.ingest.handler.lambda_handler"]
  }

  environment {
    variables = {
      TENANTS_TABLE     = aws_dynamodb_table.tenants.name
      IDEMPOTENCY_TABLE = aws_dynamodb_table.idempotency.name
      EVENTS_BUCKET     = aws_s3_bucket.events.bucket
      EVENTS_QUEUE_URL  = aws_sqs_queue.events.url
    }
  }
}

resource "aws_apigatewayv2_api" "events" {
  name          = "p9-events"
  protocol_type = "HTTP"
}

resource "aws_apigatewayv2_integration" "ingest" {
  api_id                 = aws_apigatewayv2_api.events.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.ingest.invoke_arn
  payload_format_version = "2.0"
}

resource "aws_apigatewayv2_route" "ingest" {
  api_id    = aws_apigatewayv2_api.events.id
  route_key = "POST /events"
  target    = "integrations/${aws_apigatewayv2_integration.ingest.id}"
}

resource "aws_apigatewayv2_stage" "events" {
  api_id      = aws_apigatewayv2_api.events.id
  name        = "$default"
  auto_deploy = true
}

resource "aws_lambda_permission" "ingest" {
  statement_id  = "AllowApiGateway"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.ingest.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.events.execution_arn}/*/*"
}
