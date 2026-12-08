# Infrastructure (AWS services, emulated locally: no AWS account, no cost)

```
 upload ──▶ API ──▶ S3 bucket  mtk-media/media/<uuid>.png
                       │ ObjectCreated (prefix media/)
                       ▼
                 SQS mtk-thumbnails ──(3 failed receives)──▶ SQS mtk-thumbnails-dlq
                       │ batch of ≤10, partial-batch failures
                       ▼
       Lambda mtk-thumbnail  (or `python -m app.worker.thumbnails`)
                       │ 320 px JPEG
                       ▼
                 S3 mtk-media/thumbnails/<uuid>.jpg  (expires after 30 days)
                       ▲
 GET /api/v1/assets/{id}/thumbnail ──▶ presigned URL (15 min)
```

The handler is one file, [`backend/app/services/thumbnails.py`](../backend/app/services/thumbnails.py): Lambda
runs `thumbnails.lambda_handler`, and the local consumer calls the same `handle_event` with the same event shape.

| Path | What it is |
|---|---|
| `terraform/` | Bucket (encryption, public access block, lifecycle), queue + DLQ + queue policy, S3 → SQS notification, Lambda (least-privilege role, log group, SQS trigger with `ReportBatchItemFailures`), IAM policy for the app |
| `lambda/build_thumbnail_lambda.py` | Builds `lambda/dist/thumbnail.zip` (handler + Linux Pillow wheels) |
| `localstack/init/01-bootstrap.sh` | Same resources without Terraform, created when LocalStack starts |

## Run it

**A. Docker + LocalStack (everything, incl. Lambda runtime):**
```powershell
docker compose -f docker-compose.yml -f docker-compose.aws.yml up --build     # bootstrap script creates resources
# or with Terraform (deploys the real Lambda into LocalStack):
$env:MTK_SKIP_BOOTSTRAP = "1"; docker compose -f docker-compose.yml -f docker-compose.aws.yml up -d localstack
python infra/lambda/build_thumbnail_lambda.py
cd infra/terraform; terraform init; terraform apply -var-file=localstack.tfvars
```

**B. No Docker (what CI runs, `infra` job):** moto emulates S3/SQS/IAM in a Python process. It cannot execute
Lambda code (that needs Docker), so `create_lambda=false` and the local consumer processes the queue.
```powershell
python -m moto.server -p 4566                       # terminal 1
cd infra/terraform; terraform init; terraform apply -var-file=moto.tfvars
# terminal 2: API on S3 (see README "File storage"), S3_KEY_PREFIX=media/
# terminal 3:
$env:THUMBNAIL_QUEUE_URL = "http://127.0.0.1:4566/123456789012/mtk-thumbnails"; python -m app.worker.thumbnails
python scripts/check_thumbnail_flow.py --api http://localhost:8000      # -> results/thumbnail_flow.md
```

Measured on the laptop (moto, path B): thumbnail available a median **0.45 s** after the upload request
([`results/thumbnail_flow.md`](../results/thumbnail_flow.md)). `terraform apply` of `moto.tfvars` creates 9 resources.

**Honesty note:** tested on LocalStack/moto only; nothing here has been deployed to AWS. `aws.tfvars.example`
shows the switch (`localstack = false`), which would need an AWS account.
