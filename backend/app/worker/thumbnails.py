"""
SQS consumer for thumbnails when no Lambda runs the handler (moto without Docker, or a single small server).

    python -m app.worker.thumbnails            # long-polls THUMBNAIL_QUEUE_URL until stopped
    python -m app.worker.thumbnails --once     # one receive (used by tests and scripts)

It gives ``app.services.thumbnails.handle_event`` exactly the event shape Lambda's SQS trigger sends, and deletes
only the messages that succeeded; failed ones become visible again and reach the dead-letter queue after
``maxReceiveCount`` receives, as with Lambda.
"""

from __future__ import annotations

import argparse
import logging
import signal
import sys
from typing import Any

from app.core.config import settings
from app.services import thumbnails

logger = logging.getLogger(__name__)


def aws_client(service: str) -> Any:
    """boto3 client for the configured S3-compatible endpoint (LocalStack/moto) or AWS itself."""
    import boto3

    region = settings.S3_REGION if settings.S3_REGION and settings.S3_REGION != "auto" else "us-east-1"
    return boto3.client(
        service,
        endpoint_url=settings.S3_ENDPOINT_URL or None,
        region_name=region,
        aws_access_key_id=settings.S3_ACCESS_KEY_ID or None,
        aws_secret_access_key=settings.S3_SECRET_ACCESS_KEY or None,
    )


def poll_once(sqs: Any, s3: Any, queue_url: str, wait_seconds: int = 10) -> tuple[int, int]:
    """Receive up to 10 messages, process them, delete the successful ones. Returns (received, failed)."""
    batch = sqs.receive_message(QueueUrl=queue_url, MaxNumberOfMessages=10, WaitTimeSeconds=wait_seconds).get(
        "Messages", []
    )
    if not batch:
        return 0, 0
    event = {
        "Records": [
            {
                "messageId": m["MessageId"],
                "receiptHandle": m["ReceiptHandle"],
                "body": m["Body"],
                "eventSource": "aws:sqs",
            }
            for m in batch
        ]
    }
    failed = {f["itemIdentifier"] for f in thumbnails.handle_event(event, s3=s3)["batchItemFailures"]}
    done = [m for m in batch if m["MessageId"] not in failed]
    if done:
        sqs.delete_message_batch(
            QueueUrl=queue_url,
            Entries=[{"Id": str(i), "ReceiptHandle": m["ReceiptHandle"]} for i, m in enumerate(done)],
        )
    return len(batch), len(failed)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.worker.thumbnails")
    parser.add_argument("--once", action="store_true", help="receive one batch and exit")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if not settings.THUMBNAIL_QUEUE_URL:
        print("THUMBNAIL_QUEUE_URL is not set.", file=sys.stderr)
        return 1
    sqs, s3 = aws_client("sqs"), aws_client("s3")
    running = True

    def _stop(*_: object) -> None:
        nonlocal running
        running = False

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)
    while running:
        received, failed = poll_once(sqs, s3, settings.THUMBNAIL_QUEUE_URL, wait_seconds=1 if args.once else 10)
        if received:
            logger.info("Thumbnail batch: %d messages, %d failed", received, failed)
        if args.once:
            break
    return 0


if __name__ == "__main__":
    sys.exit(main())
