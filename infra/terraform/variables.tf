variable "localstack" {
  description = "Target LocalStack (or moto) instead of AWS. Default true: nothing here touches a real account."
  type        = bool
  default     = true
}

variable "localstack_endpoint" {
  description = "LocalStack/moto edge endpoint."
  type        = string
  default     = "http://localhost:4566"
}

variable "region" {
  type    = string
  default = "us-east-1"
}

variable "bucket_name" {
  description = "Media bucket (S3_BUCKET in the app)."
  type        = string
  default     = "mtk-media"
}

variable "media_prefix" {
  description = "Prefix of the app's objects (S3_KEY_PREFIX). Only these trigger thumbnails."
  type        = string
  default     = "media/"
}

variable "thumbnail_prefix" {
  description = "Where thumbnails are written (THUMBNAIL_PREFIX)."
  type        = string
  default     = "thumbnails/"
}

variable "thumbnail_retention_days" {
  description = "Thumbnails are derived data: expire them (they are recreated on the next upload)."
  type        = number
  default     = 30
}

variable "lambda_zip" {
  description = "Built by `python infra/lambda/build_thumbnail_lambda.py`."
  type        = string
  default     = "../lambda/dist/thumbnail.zip"
}

variable "create_lambda" {
  description = "Create the Lambda and its trigger. false = SQS only, consumed by `python -m app.worker.thumbnails`."
  type        = bool
  default     = true
}

variable "max_receive_count" {
  description = "Deliveries before a message is moved to the dead-letter queue."
  type        = number
  default     = 3
}
