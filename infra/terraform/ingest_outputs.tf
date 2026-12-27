output "events_api_endpoint" {
  description = "Base URL of the HTTP API. POST /events accepts a transaction."
  value       = aws_apigatewayv2_api.events.api_endpoint
}

output "events_bucket" {
  description = "Bucket that stores raw events as partitioned Parquet."
  value       = aws_s3_bucket.events.bucket
}

output "events_queue_url" {
  description = "Queue that receives each newly accepted event."
  value       = aws_sqs_queue.events.url
}

output "tenants_table" {
  description = "Table of tenant ids and API key hashes."
  value       = aws_dynamodb_table.tenants.name
}
