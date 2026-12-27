# Milestone 6 monitoring.
#
# X-Ray tracing is turned on for the ingest and scoring functions. CloudWatch
# alarms notify an SNS topic when the scoring function errors. A drift alarm
# watches the custom metric FraudRisk/DriftScore, which a deployed drift job
# would publish. That job was not run here, and no alarm was created in AWS.
#
# Bedrock explanations are not included. They are optional, and they spend
# credits per token.

resource "aws_sns_topic" "alerts" {
  name = "p9-alerts"
}

resource "aws_cloudwatch_metric_alarm" "score_errors" {
  alarm_name          = "p9-score-errors"
  alarm_description   = "Scoring Lambda errors in a five-minute period."
  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]

  dimensions = {
    FunctionName = aws_lambda_function.score.function_name
  }
}

resource "aws_cloudwatch_metric_alarm" "drift" {
  alarm_name          = "p9-feature-drift"
  alarm_description   = "Recent Amount or V1 mean moved away from the training reference."
  namespace           = "FraudRisk"
  metric_name         = "DriftScore"
  statistic           = "Maximum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
}

resource "aws_cloudwatch_dashboard" "fraud" {
  dashboard_name = "p9-fraud"
  dashboard_body = jsonencode({
    widgets = [
      {
        type   = "metric"
        width  = 12
        height = 6
        properties = {
          title  = "Scoring errors and invocations"
          region = var.aws_region
          metrics = [
            ["AWS/Lambda", "Errors", "FunctionName", aws_lambda_function.score.function_name],
            [".", "Invocations", ".", "."],
          ]
        }
      },
      {
        type   = "metric"
        width  = 12
        height = 6
        properties = {
          title  = "Drift score"
          region = var.aws_region
          metrics = [
            ["FraudRisk", "DriftScore"],
          ]
        }
      },
    ]
  })
}
