"""
Thumbnails for images stored in S3: S3 ObjectCreated event -> SQS -> this handler -> ``thumbnails/<name>.jpg``.

The same file is deployed two ways (one source of truth):

* **AWS Lambda / LocalStack**: ``infra/lambda/build_thumbnail_lambda.py`` zips this module with Pillow; the
  handler is ``thumbnails.lambda_handler``, triggered by the SQS queue (event source mapping, batch of messages).
* **Without Lambda** (moto, no Docker): ``python -m app.worker.thumbnails`` polls the same queue and calls
  ``handle_event`` with the same event shape, then deletes the messages that succeeded.

Standalone on purpose: only the standard library, boto3 and Pillow, no ``app.*`` imports, so it runs inside Lambda.
Failed messages are reported in ``batchItemFailures`` (partial batch response): only they are retried, and after
``maxReceiveCount`` attempts SQS moves them to the dead-letter queue.
"""

from __future__ import annotations

import io
import json
import logging
import os
import posixpath
from typing import Any
from urllib.parse import unquote_plus

logger = logging.getLogger(__name__)

IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp")
THUMBNAIL_PREFIX = os.environ.get("THUMBNAIL_PREFIX", "thumbnails/")
THUMBNAIL_SIZE = int(os.environ.get("THUMBNAIL_SIZE", "320"))
MAX_SOURCE_BYTES = int(os.environ.get("THUMBNAIL_MAX_SOURCE_BYTES", str(25 * 1024 * 1024)))
MAX_PIXELS = 40_000_000  # refuse decompression bombs (a tiny file that decodes to a huge image)


def thumbnail_key(object_key: str, prefix: str = THUMBNAIL_PREFIX) -> str:
    """``media/abc.png`` -> ``thumbnails/abc.jpg`` (flat: storage keys are unique UUID names)."""
    stem = posixpath.splitext(posixpath.basename(object_key))[0]
    return f"{prefix}{stem}.jpg"


def wants_thumbnail(object_key: str, prefix: str = THUMBNAIL_PREFIX) -> bool:
    return object_key.lower().endswith(IMAGE_EXTENSIONS) and not object_key.startswith(prefix)


def make_thumbnail(data: bytes, size: int = THUMBNAIL_SIZE) -> bytes:
    """JPEG at most ``size`` px on the long side, EXIF orientation applied, transparency flattened on white."""
    from PIL import Image, ImageOps

    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    with Image.open(io.BytesIO(data)) as source:
        source.seek(0)  # first frame of a GIF/WebP animation
        img: Image.Image = ImageOps.exif_transpose(source)
        img.thumbnail((size, size))
        if img.mode in ("RGBA", "LA", "P"):
            rgba = img.convert("RGBA")
            background = Image.new("RGB", rgba.size, (255, 255, 255))
            background.paste(rgba, mask=rgba.split()[-1])
            img = background
        elif img.mode != "RGB":
            img = img.convert("RGB")
        out = io.BytesIO()
        img.save(out, "JPEG", quality=82, optimize=True, progressive=True)
        return out.getvalue()


def process_object(s3: Any, bucket: str, key: str) -> str | None:
    """Make the thumbnail for one object. Returns its key, or None when the object is not a (small enough) image."""
    if not wants_thumbnail(key):
        return None
    head = s3.head_object(Bucket=bucket, Key=key)
    if head.get("ContentLength", 0) > MAX_SOURCE_BYTES:
        logger.info("Skipping %s: larger than %d bytes", key, MAX_SOURCE_BYTES)
        return None
    data = s3.get_object(Bucket=bucket, Key=key)["Body"].read()
    target = thumbnail_key(key)
    s3.put_object(
        Bucket=bucket,
        Key=target,
        Body=make_thumbnail(data),
        ContentType="image/jpeg",
        CacheControl="private, max-age=86400",
        Metadata={"source-key": key},
    )
    return target


def _s3_records(message_body: str) -> list[tuple[str, str]]:
    """(bucket, key) pairs from an S3 event notification delivered through SQS. ``s3:TestEvent`` yields none."""
    payload = json.loads(message_body)
    pairs = []
    for record in payload.get("Records", []):
        if not str(record.get("eventName", "")).startswith("ObjectCreated"):
            continue
        s3_part = record.get("s3", {})
        pairs.append((s3_part["bucket"]["name"], unquote_plus(s3_part["object"]["key"])))
    return pairs


def handle_event(event: dict[str, Any], s3: Any = None) -> dict[str, Any]:
    """Process an SQS batch. Returns the Lambda partial-batch response."""
    if s3 is None:
        import boto3

        s3 = boto3.client("s3")  # AWS_ENDPOINT_URL (LocalStack) is honoured by boto3 itself
    failures = []
    for message in event.get("Records", []):
        try:
            for bucket, key in _s3_records(message["body"]):
                made = process_object(s3, bucket, key)
                if made:
                    logger.info("Thumbnail %s -> %s", key, made)
        except Exception:  # noqa: BLE001 - one bad message must not fail the whole batch
            logger.exception("Thumbnail failed for message %s", message.get("messageId"))
            failures.append({"itemIdentifier": message.get("messageId")})
    return {"batchItemFailures": failures}


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """AWS Lambda entry point (SQS trigger with ReportBatchItemFailures)."""
    logging.getLogger().setLevel(logging.INFO)
    return handle_event(event)
