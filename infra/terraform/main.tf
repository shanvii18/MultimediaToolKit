# Media bucket -> (ObjectCreated under media_prefix) -> SQS queue (+ DLQ) -> thumbnail Lambda.

resource "aws_s3_bucket" "media" {
  bucket        = var.bucket_name
  force_destroy = var.localstack # never on AWS: deleting the stack must not delete user files
}

resource "aws_s3_bucket_public_access_block" "media" {
  bucket                  = aws_s3_bucket.media.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "media" {
  bucket = aws_s3_bucket.media.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "media" {
  bucket = aws_s3_bucket.media.id

  rule {
    id     = "expire-thumbnails"
    status = "Enabled"
    filter {
      prefix = var.thumbnail_prefix
    }
    expiration {
      days = var.thumbnail_retention_days
    }
  }

  rule {
    id     = "abort-incomplete-uploads"
    status = "Enabled"
    filter {}
    abort_incomplete_multipart_upload {
      days_after_initiation = 1
    }
  }
}

resource "aws_sqs_queue" "thumbnails_dlq" {
  name                      = "mtk-thumbnails-dlq"
  message_retention_seconds = 1209600 # 14 days to inspect failures
}

resource "aws_sqs_queue" "thumbnails" {
  name                       = "mtk-thumbnails"
  visibility_timeout_seconds = 180 # >= 6x the Lambda timeout (AWS guidance for SQS triggers)
  message_retention_seconds  = 86400
  receive_wait_time_seconds  = 10 # long polling
  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.thumbnails_dlq.arn
    maxReceiveCount     = var.max_receive_count
  })
}

# Only this bucket may send to the queue.
data "aws_iam_policy_document" "queue" {
  statement {
    actions   = ["sqs:SendMessage"]
    resources = [aws_sqs_queue.thumbnails.arn]
    principals {
      type        = "Service"
      identifiers = ["s3.amazonaws.com"]
    }
    condition {
      test     = "ArnEquals"
      variable = "aws:SourceArn"
      values   = [aws_s3_bucket.media.arn]
    }
  }
}

resource "aws_sqs_queue_policy" "thumbnails" {
  queue_url = aws_sqs_queue.thumbnails.id
  policy    = data.aws_iam_policy_document.queue.json
}

resource "aws_s3_bucket_notification" "media" {
  bucket = aws_s3_bucket.media.id
  queue {
    queue_arn     = aws_sqs_queue.thumbnails.arn
    events        = ["s3:ObjectCreated:*"]
    filter_prefix = var.media_prefix
  }
  depends_on = [aws_sqs_queue_policy.thumbnails]
}

# Least-privilege policy for the API/worker (attach to their role or user; no access keys are created here,
# because keys in Terraform state would be secrets in a file).
data "aws_iam_policy_document" "app" {
  statement {
    sid       = "MediaObjects"
    actions   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
    resources = ["${aws_s3_bucket.media.arn}/${var.media_prefix}*"]
  }
  statement {
    sid       = "ReadThumbnails"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.media.arn}/${var.thumbnail_prefix}*"]
  }
  statement {
    sid       = "BucketCheck"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.media.arn]
  }
}

resource "aws_iam_policy" "app" {
  name   = "mtk-app-storage"
  policy = data.aws_iam_policy_document.app.json
}
