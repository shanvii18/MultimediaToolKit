#!/bin/bash
# Runs inside LocalStack when it is ready: the same resources Terraform creates (infra/terraform), so the
# stack works with `docker compose ... up` alone. Idempotent.
set -euo pipefail
if [ "${MTK_SKIP_BOOTSTRAP:-0}" = "1" ]; then
  echo "mtk bootstrap skipped (resources come from Terraform: infra/terraform, localstack.tfvars)"
  exit 0
fi
awslocal s3api create-bucket --bucket mtk-media >/dev/null 2>&1 || true
awslocal s3api put-bucket-lifecycle-configuration --bucket mtk-media --lifecycle-configuration '{
  "Rules": [{"ID": "expire-thumbnails", "Status": "Enabled", "Filter": {"Prefix": "thumbnails/"},
             "Expiration": {"Days": 30}}]}'
DLQ_URL=$(awslocal sqs create-queue --queue-name mtk-thumbnails-dlq --query QueueUrl --output text)
DLQ_ARN=$(awslocal sqs get-queue-attributes --queue-url "$DLQ_URL" --attribute-names QueueArn --query Attributes.QueueArn --output text)
awslocal sqs create-queue --queue-name mtk-thumbnails --attributes "{
  \"VisibilityTimeout\": \"60\",
  \"RedrivePolicy\": \"{\\\"deadLetterTargetArn\\\":\\\"$DLQ_ARN\\\",\\\"maxReceiveCount\\\":\\\"3\\\"}\"}" >/dev/null
QUEUE_ARN=arn:aws:sqs:us-east-1:000000000000:mtk-thumbnails
awslocal s3api put-bucket-notification-configuration --bucket mtk-media --notification-configuration "{
  \"QueueConfigurations\": [{\"QueueArn\": \"$QUEUE_ARN\", \"Events\": [\"s3:ObjectCreated:*\"],
    \"Filter\": {\"Key\": {\"FilterRules\": [{\"Name\": \"prefix\", \"Value\": \"media/\"}]}}}]}"
echo "mtk bootstrap: bucket mtk-media, queues mtk-thumbnails (+DLQ), S3 -> SQS notification ready"
