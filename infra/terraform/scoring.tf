# Milestone 4 scoring resources.
#
# The scoring function uses the same container image as ingest. The image
# command selects the SQS handler. The function stays outside a VPC.
#
# Decisions and tenant settings are provisioned DynamoDB tables, 2 read and
# 2 write units each. With the milestone 2 tables, the account uses 8 read
# and 8 write units, inside the 25/25 always-free allowance.
#
# The model object is uploaded separately, after training. This milestone
# does not upload it and does not deploy these resources.

resource "aws_dynamodb_table" "decisions" {
  name         = "p9-decisions"
  billing_mode = "PROVISIONED"
  hash_key     = "tenant_id"
  range_key    = "event_id"

  read_capacity  = 2
  write_capacity = 2

  attribute {
    name = "tenant_id"
    type = "S"
  }

  attribute {
    name = "event_id"
    type = "S"
  }
}

resource "aws_dynamodb_table" "tenant_settings" {
  name         = "p9-tenant-settings"
  billing_mode = "PROVISIONED"
  hash_key     = "tenant_id"

  read_capacity  = 2
  write_capacity = 2

  attribute {
    name = "tenant_id"
    type = "S"
  }
}

resource "aws_iam_role" "score" {
  name = "p9-score"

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

resource "aws_iam_role_policy" "score" {
  name = "p9-score"
  role = aws_iam_role.score.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "sqs:ReceiveMessage",
          "sqs:DeleteMessage",
          "sqs:GetQueueAttributes",
        ]
        Resource = aws_sqs_queue.events.arn
      },
      {
        Effect   = "Allow"
        Action   = ["s3:GetObject"]
        Resource = "${aws_s3_bucket.events.arn}/models/*"
      },
      {
        Effect = "Allow"
        Action = [
          "dynamodb:GetItem",
          "dynamodb:PutItem",
        ]
        Resource = aws_dynamodb_table.decisions.arn
      },
      {
        Effect   = "Allow"
        Action   = ["dynamodb:GetItem"]
        Resource = aws_dynamodb_table.tenant_settings.arn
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

resource "aws_lambda_function" "score" {
  function_name = "p9-score"
  role          = aws_iam_role.score.arn
  package_type  = "Image"
  image_uri     = var.lambda_image_uri
  timeout       = 30
  memory_size   = 1024

  tracing_config {
    mode = "Active"
  }

  image_config {
    command = ["fraud_risk.scoring.handler.score_handler"]
  }

  environment {
    variables = {
      DECISIONS_TABLE       = aws_dynamodb_table.decisions.name
      TENANT_SETTINGS_TABLE = aws_dynamodb_table.tenant_settings.name
      MODEL_BUCKET          = aws_s3_bucket.events.bucket
      MODEL_KEY             = "models/model.joblib"
    }
  }
}

resource "aws_lambda_event_source_mapping" "score" {
  event_source_arn        = aws_sqs_queue.events.arn
  function_name           = aws_lambda_function.score.arn
  batch_size              = 5
  function_response_types = ["ReportBatchItemFailures"]
}

resource "aws_iam_role" "read_decision" {
  name = "p9-read-decision"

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

resource "aws_iam_role_policy" "read_decision" {
  name = "p9-read-decision"
  role = aws_iam_role.read_decision.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["dynamodb:GetItem"]
        Resource = [aws_dynamodb_table.tenants.arn, aws_dynamodb_table.decisions.arn]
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
    ]
  })
}

resource "aws_lambda_function" "read_decision" {
  function_name = "p9-read-decision"
  role          = aws_iam_role.read_decision.arn
  package_type  = "Image"
  image_uri     = var.lambda_image_uri
  timeout       = 10
  memory_size   = 256

  image_config {
    command = ["fraud_risk.scoring.handler.read_handler"]
  }

  environment {
    variables = {
      TENANTS_TABLE   = aws_dynamodb_table.tenants.name
      DECISIONS_TABLE = aws_dynamodb_table.decisions.name
    }
  }
}

resource "aws_apigatewayv2_integration" "read_decision" {
  api_id                 = aws_apigatewayv2_api.events.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.read_decision.invoke_arn
  payload_format_version = "2.0"
}

resource "aws_apigatewayv2_route" "read_decision" {
  api_id    = aws_apigatewayv2_api.events.id
  route_key = "GET /decisions/{event_id}"
  target    = "integrations/${aws_apigatewayv2_integration.read_decision.id}"
}

resource "aws_lambda_permission" "read_decision" {
  statement_id  = "AllowApiGatewayRead"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.read_decision.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.events.execution_arn}/*/*"
}
