output "bucket" {
  description = "S3_BUCKET for the app."
  value       = aws_s3_bucket.media.bucket
}

output "thumbnail_queue_url" {
  description = "THUMBNAIL_QUEUE_URL (only needed by `python -m app.worker.thumbnails`)."
  value       = aws_sqs_queue.thumbnails.url
}

output "dead_letter_queue_url" {
  value = aws_sqs_queue.thumbnails_dlq.url
}

output "lambda_function" {
  value = var.create_lambda ? aws_lambda_function.thumbnail[0].function_name : null
}

output "app_policy_arn" {
  description = "Attach to the API/worker identity."
  value       = aws_iam_policy.app.arn
}
