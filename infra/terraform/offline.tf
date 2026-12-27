# Milestone 5 offline pipeline.
#
# The Glue crawler catalogs s3://<events>/raw/. Crawlers bill while they run,
# so the daily schedule stays DISABLED until someone chooses to turn it on.
# The Athena workgroup stops a query that would scan more than 100 MB.
#
# Step Functions starts the crawler, waits, and runs the training-feature
# query and the daily report. Retraining uses the same Python trainer; the
# state machine invokes that function after the feature query. None of these
# resources were created in AWS from this repository.

resource "aws_glue_catalog_database" "fraud" {
  name = "p9_fraud"
}

resource "aws_iam_role" "glue" {
  name = "p9-glue-crawler"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Action    = "sts:AssumeRole"
        Effect    = "Allow"
        Principal = { Service = "glue.amazonaws.com" }
      }
    ]
  })
}

resource "aws_iam_role_policy" "glue" {
  name = "p9-glue-crawler"
  role = aws_iam_role.glue.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "s3:GetObject",
          "s3:ListBucket",
        ]
        Resource = [
          aws_s3_bucket.events.arn,
          "${aws_s3_bucket.events.arn}/raw/*",
        ]
      },
      {
        Effect = "Allow"
        Action = [
          "glue:GetDatabase",
          "glue:GetTable",
          "glue:CreateTable",
          "glue:UpdateTable",
          "glue:BatchCreatePartition",
          "glue:CreatePartition",
          "glue:UpdatePartition",
          "glue:GetPartition",
          "glue:BatchGetPartition",
        ]
        Resource = "*"
      },
    ]
  })
}

resource "aws_glue_crawler" "events" {
  name          = "p9-events"
  role          = aws_iam_role.glue.arn
  database_name = aws_glue_catalog_database.fraud.name

  s3_target {
    path = "s3://${aws_s3_bucket.events.bucket}/raw/"
  }
}

resource "aws_athena_workgroup" "fraud" {
  name = "p9-fraud"

  configuration {
    enforce_workgroup_configuration    = true
    publish_cloudwatch_metrics_enabled = true
    bytes_scanned_cutoff_per_query     = 104857600

    result_configuration {
      output_location = "s3://${aws_s3_bucket.events.bucket}/athena-results/"
    }
  }
}

resource "aws_iam_role" "states" {
  name = "p9-daily-states"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Action    = "sts:AssumeRole"
        Effect    = "Allow"
        Principal = { Service = "states.amazonaws.com" }
      }
    ]
  })
}

resource "aws_iam_role_policy" "states" {
  name = "p9-daily-states"
  role = aws_iam_role.states.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "glue:StartCrawler",
          "glue:GetCrawler",
        ]
        Resource = aws_glue_crawler.events.arn
      },
      {
        Effect = "Allow"
        Action = [
          "athena:StartQueryExecution",
          "athena:StopQueryExecution",
          "athena:GetQueryExecution",
          "athena:GetQueryResults",
        ]
        Resource = aws_athena_workgroup.fraud.arn
      },
      {
        Effect = "Allow"
        Action = [
          "events:PutTargets",
          "events:PutRule",
          "events:DescribeRule",
        ]
        Resource = "arn:aws:events:${var.aws_region}:${data.aws_caller_identity.current.account_id}:rule/StepFunctionsGetEventsForAthenaQueryRule"
      },
      {
        Effect   = "Allow"
        Action   = ["lambda:InvokeFunction"]
        Resource = aws_lambda_function.retrain.arn
      },
      {
        Effect = "Allow"
        Action = [
          "s3:GetBucketLocation",
          "s3:GetObject",
          "s3:ListBucket",
          "s3:PutObject",
        ]
        Resource = [
          aws_s3_bucket.events.arn,
          "${aws_s3_bucket.events.arn}/*",
        ]
      },
    ]
  })
}

resource "aws_sfn_state_machine" "daily" {
  name     = "p9-daily"
  role_arn = aws_iam_role.states.arn

  definition = jsonencode({
    Comment = "Catalog raw events, then build training features and the daily report."
    StartAt = "StartCrawler"
    States = {
      StartCrawler = {
        Type     = "Task"
        Resource = "arn:aws:states:::aws-sdk:glue:startCrawler"
        Parameters = {
          Name = aws_glue_crawler.events.name
        }
        Next = "WaitForCrawler"
      }
      WaitForCrawler = {
        Type    = "Wait"
        Seconds = 30
        Next    = "GetCrawler"
      }
      GetCrawler = {
        Type     = "Task"
        Resource = "arn:aws:states:::aws-sdk:glue:getCrawler"
        Parameters = {
          Name = aws_glue_crawler.events.name
        }
        ResultPath = "$.crawler"
        Next       = "CrawlerDone"
      }
      CrawlerDone = {
        Type = "Choice"
        Choices = [
          {
            Variable     = "$.crawler.Crawler.State"
            StringEquals = "READY"
            Next         = "TrainingFeatures"
          }
        ]
        Default = "WaitForCrawler"
      }
      TrainingFeatures = {
        Type     = "Task"
        Resource = "arn:aws:states:::athena:startQueryExecution.sync"
        Parameters = {
          QueryString = "SELECT tenant_id, event_id, time_seconds, v1, v2, v3, v4, v5, v6, v7, v8, v9, v10, v11, v12, v13, v14, v15, v16, v17, v18, v19, v20, v21, v22, v23, v24, v25, v26, v27, v28, amount, class_label FROM p9_fraud.events"
          WorkGroup   = aws_athena_workgroup.fraud.name
          ResultConfiguration = {
            OutputLocation = "s3://${aws_s3_bucket.events.bucket}/athena-results/training/"
          }
        }
        Next = "DailyReport"
      }
      DailyReport = {
        Type     = "Task"
        Resource = "arn:aws:states:::athena:startQueryExecution.sync"
        Parameters = {
          QueryString = "SELECT tenant_id, dt, COUNT(*) AS event_count FROM p9_fraud.events GROUP BY tenant_id, dt"
          WorkGroup   = aws_athena_workgroup.fraud.name
          ResultConfiguration = {
            OutputLocation = "s3://${aws_s3_bucket.events.bucket}/athena-results/daily/"
          }
        }
        Next = "Retrain"
      }
      Retrain = {
        Type     = "Task"
        Resource = aws_lambda_function.retrain.arn
        End      = true
      }
    }
  })
}

resource "aws_iam_role" "retrain" {
  name = "p9-retrain"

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

resource "aws_iam_role_policy" "retrain" {
  name = "p9-retrain"
  role = aws_iam_role.retrain.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "s3:GetObject",
          "s3:PutObject",
        ]
        Resource = "${aws_s3_bucket.events.arn}/*"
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

resource "aws_lambda_function" "retrain" {
  function_name = "p9-retrain"
  role          = aws_iam_role.retrain.arn
  package_type  = "Image"
  image_uri     = var.lambda_image_uri
  timeout       = 300
  memory_size   = 2048

  image_config {
    command = ["fraud_risk.offline.retrain.retrain_handler"]
  }

  environment {
    variables = {
      FEATURES_PATH = "/tmp/training_features.csv"
      ARTIFACT_DIR  = "/tmp/artifacts"
    }
  }
}

resource "aws_cloudwatch_event_rule" "daily" {
  name                = "p9-daily"
  description         = "Starts the daily offline pipeline. Disabled until the operator enables it."
  schedule_expression = "cron(0 6 * * ? *)"
  state               = "DISABLED"
}

resource "aws_iam_role" "events" {
  name = "p9-daily-events"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Action    = "sts:AssumeRole"
        Effect    = "Allow"
        Principal = { Service = "events.amazonaws.com" }
      }
    ]
  })
}

resource "aws_iam_role_policy" "events" {
  name = "p9-daily-events"
  role = aws_iam_role.events.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["states:StartExecution"]
        Resource = aws_sfn_state_machine.daily.arn
      }
    ]
  })
}

resource "aws_cloudwatch_event_target" "daily" {
  rule     = aws_cloudwatch_event_rule.daily.name
  arn      = aws_sfn_state_machine.daily.arn
  role_arn = aws_iam_role.events.arn
}
