#!/bin/bash
# Runs inside LocalStack when it is ready: the same resources Terraform creates (infra/terraform), so the
# stack works with `docker compose ... up` alone. Idempotent.
set -euo pipefail
awslocal s3api create-bucket --bucket mtk-media >/dev/null 2>&1 || true
awslocal s3api put-bucket-lifecycle-configuration --bucket mtk-media --lifecycle-configuration '{
  "Rules": [{"ID": "expire-thumbnails", "Status": "Enabled", "Filter": {"Prefix": "thumbnails/"},
             "Expiration": {"Days": 30}}]}'
DLQ_URL=$(awslocal sqs create-queue --queue-name mtk-thumbnails-dlq --query QueueUrl --output text)
DLQ_ARN=$(awslocal sqs get-queue-attributes --queue-url "$DLQ_URL" --attribute-names QueueArn --query Attributes.QueueArn --output text)
awslocal sqs create-queue --queue-name mtk-thumbnails --attributes "{
  \"VisibilityTimeout\": \"60\",
  \"RedrivePolicy\": \"{\\\"deadLetterTargetArn\\\":\\\"$DLQ_ARN\\\",\\\"maxReceiveCount\\\":\\\"3\\\"}\"}" >/dev/null
echo "mtk bootstrap: bucket mtk-media, queues mtk-thumbnails (+DLQ) ready"
