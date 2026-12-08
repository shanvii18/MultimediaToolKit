# Thumbnail function, triggered by the SQS queue with partial-batch responses.

data "aws_iam_policy_document" "lambda_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "thumbnail" {
  count              = var.create_lambda ? 1 : 0
  name               = "mtk-thumbnail-lambda"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume.json
}

data "aws_iam_policy_document" "thumbnail" {
  statement {
    sid       = "ReadSources"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.media.arn}/${var.media_prefix}*"]
  }
  statement {
    sid       = "WriteThumbnails"
    actions   = ["s3:PutObject"]
    resources = ["${aws_s3_bucket.media.arn}/${var.thumbnail_prefix}*"]
  }
  statement {
    sid       = "ConsumeQueue"
    actions   = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes"]
    resources = [aws_sqs_queue.thumbnails.arn]
  }
  statement {
    sid       = "Logs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["arn:aws:logs:*:*:log-group:/aws/lambda/mtk-thumbnail:*"]
  }
}

resource "aws_iam_role_policy" "thumbnail" {
  count  = var.create_lambda ? 1 : 0
  name   = "mtk-thumbnail"
  role   = aws_iam_role.thumbnail[0].id
  policy = data.aws_iam_policy_document.thumbnail.json
}

resource "aws_cloudwatch_log_group" "thumbnail" {
  count             = var.create_lambda ? 1 : 0
  name              = "/aws/lambda/mtk-thumbnail"
  retention_in_days = 7
}

resource "aws_lambda_function" "thumbnail" {
  count            = var.create_lambda ? 1 : 0
  function_name    = "mtk-thumbnail"
  role             = aws_iam_role.thumbnail[0].arn
  runtime          = "python3.12"
  handler          = "thumbnails.lambda_handler"
  filename         = var.lambda_zip
  source_code_hash = filebase64sha256(var.lambda_zip)
  timeout          = 30
  memory_size      = 512

  environment {
    variables = {
      THUMBNAIL_PREFIX = var.thumbnail_prefix
      THUMBNAIL_SIZE   = "320"
    }
  }

  depends_on = [aws_cloudwatch_log_group.thumbnail, aws_iam_role_policy.thumbnail]
}

resource "aws_lambda_event_source_mapping" "thumbnails" {
  count                              = var.create_lambda ? 1 : 0
  event_source_arn                   = aws_sqs_queue.thumbnails.arn
  function_name                      = aws_lambda_function.thumbnail[0].arn
  batch_size                         = 10
  maximum_batching_window_in_seconds = 2
  function_response_types            = ["ReportBatchItemFailures"] # retry only the failed messages
}
