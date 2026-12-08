"""Phase 8: S3 ObjectCreated -> SQS -> thumbnail handler (the Lambda code), run in-process with moto."""

from __future__ import annotations

import io
import json

import boto3
import pytest
from botocore.config import Config
from fastapi.testclient import TestClient
from moto import mock_aws
from PIL import Image

from app.main import app
from app.services import storage_service as storage_module
from app.services import thumbnails
from app.services.storage_service import S3StorageBackend
from app.worker.thumbnails import poll_once

BUCKET = "mtk-media"


def png(width: int = 1200, height: int = 800, mode: str = "RGB") -> bytes:
    out = io.BytesIO()
    Image.new(mode, (width, height), (200, 30, 30, 128) if mode == "RGBA" else (200, 30, 30)).save(out, "PNG")
    return out.getvalue()


@pytest.fixture
def aws():
    """Bucket with an ObjectCreated notification to a queue that has a dead-letter queue (as Terraform builds it)."""
    with mock_aws():
        cfg = Config(signature_version="s3v4", s3={"addressing_style": "path"})
        s3 = boto3.client("s3", region_name="us-east-1", config=cfg)
        sqs = boto3.client("sqs", region_name="us-east-1")
        s3.create_bucket(Bucket=BUCKET)
        dlq = sqs.create_queue(QueueName="mtk-thumbnails-dlq")["QueueUrl"]
        dlq_arn = sqs.get_queue_attributes(QueueUrl=dlq, AttributeNames=["QueueArn"])["Attributes"]["QueueArn"]
        queue = sqs.create_queue(
            QueueName="mtk-thumbnails",
            Attributes={
                "VisibilityTimeout": "0",  # failed messages come back at once in tests
                "RedrivePolicy": json.dumps({"deadLetterTargetArn": dlq_arn, "maxReceiveCount": "2"}),
            },
        )["QueueUrl"]
        arn = sqs.get_queue_attributes(QueueUrl=queue, AttributeNames=["QueueArn"])["Attributes"]["QueueArn"]
        s3.put_bucket_notification_configuration(
            Bucket=BUCKET,
            NotificationConfiguration={
                "QueueConfigurations": [
                    {
                        "QueueArn": arn,
                        "Events": ["s3:ObjectCreated:*"],
                        "Filter": {"Key": {"FilterRules": [{"Name": "prefix", "Value": "media/"}]}},
                    }
                ]
            },
        )
        yield s3, sqs, queue, dlq


def drain(s3, sqs, queue) -> int:
    total = 0
    while True:
        received, _ = poll_once(sqs, s3, queue, wait_seconds=0)
        if not received:
            return total
        total += received


def test_thumbnail_key_and_filter():
    assert thumbnails.thumbnail_key("media/abc.PNG") == "thumbnails/abc.jpg"
    assert thumbnails.wants_thumbnail("media/abc.webp")
    assert not thumbnails.wants_thumbnail("media/clip.mp4")
    assert not thumbnails.wants_thumbnail("thumbnails/abc.jpg")  # never thumbnail a thumbnail (no loops)


def test_make_thumbnail_fits_and_flattens_transparency():
    small = Image.open(io.BytesIO(thumbnails.make_thumbnail(png(1200, 800, "RGBA"))))
    assert small.format == "JPEG" and max(small.size) == thumbnails.THUMBNAIL_SIZE and small.mode == "RGB"
    assert small.size == (320, 213)  # aspect ratio kept


def test_upload_event_produces_a_thumbnail(aws):
    s3, sqs, queue, _ = aws
    s3.put_object(Bucket=BUCKET, Key="media/photo.png", Body=png())
    assert drain(s3, sqs, queue) >= 1
    thumb = s3.get_object(Bucket=BUCKET, Key="thumbnails/photo.jpg")
    assert thumb["ContentType"] == "image/jpeg" and thumb["Metadata"]["source-key"] == "media/photo.png"
    assert max(Image.open(io.BytesIO(thumb["Body"].read())).size) <= 320
    assert sqs.receive_message(QueueUrl=queue, WaitTimeSeconds=0).get("Messages") is None  # all deleted


def test_non_images_and_other_prefixes_are_ignored(aws):
    s3, sqs, queue, _ = aws
    s3.put_object(Bucket=BUCKET, Key="media/clip.mp4", Body=b"not an image")
    s3.put_object(Bucket=BUCKET, Key="other/photo.png", Body=png())  # filtered out by the notification prefix
    drain(s3, sqs, queue)
    keys = [o["Key"] for o in s3.list_objects_v2(Bucket=BUCKET).get("Contents", [])]
    assert not [k for k in keys if k.startswith("thumbnails/")]


def test_corrupt_image_fails_only_its_message_and_ends_in_the_dlq(aws):
    s3, sqs, queue, dlq = aws
    s3.put_object(Bucket=BUCKET, Key="media/broken.png", Body=b"\x89PNG not really")
    s3.put_object(Bucket=BUCKET, Key="media/good.png", Body=png())
    for _ in range(4):  # maxReceiveCount=2: after two failed receives SQS moves it to the DLQ
        poll_once(sqs, s3, queue, wait_seconds=0)
    s3.head_object(Bucket=BUCKET, Key="thumbnails/good.jpg")  # the good one was not held back by the bad one
    dead = sqs.receive_message(QueueUrl=dlq, MaxNumberOfMessages=10, WaitTimeSeconds=0).get("Messages", [])
    assert len(dead) == 1 and "broken.png" in dead[0]["Body"]


def test_lambda_handler_reports_partial_batch_failures(aws):
    s3, *_ = aws
    s3.put_object(Bucket=BUCKET, Key="media/ok.png", Body=png(64, 64))
    good = {
        "Records": [
            {"eventName": "ObjectCreated:Put", "s3": {"bucket": {"name": BUCKET}, "object": {"key": "media/ok.png"}}}
        ]
    }
    event = {
        "Records": [
            {"messageId": "1", "body": json.dumps(good)},
            {"messageId": "2", "body": "not json"},
            {"messageId": "3", "body": json.dumps({"Event": "s3:TestEvent"})},  # sent when notifications are set up
        ]
    }
    assert thumbnails.handle_event(event, s3=s3) == {"batchItemFailures": [{"itemIdentifier": "2"}]}


def test_api_thumbnail_endpoint(aws, monkeypatch):
    s3, sqs, queue, _ = aws
    backend = S3StorageBackend(bucket=BUCKET, key_prefix="media/", client=s3)
    monkeypatch.setattr(storage_module.storage_service, "backend", backend)
    api = TestClient(app)
    asset = api.post("/api/v1/media", files={"file": ("p.png", io.BytesIO(png()), "image/png")}).json()
    assert api.get(f"/api/v1/assets/{asset['id']}/thumbnail").status_code == 404  # not made yet
    drain(s3, sqs, queue)
    res = api.get(f"/api/v1/assets/{asset['id']}/thumbnail")
    assert res.status_code == 200 and "thumbnails/" in res.json()["url"] and "X-Amz-Expires" in res.json()["url"]


def test_thumbnail_endpoint_is_404_with_local_storage():
    api = TestClient(app)
    asset = api.post("/api/v1/media", files={"file": ("p.png", io.BytesIO(png(32, 32)), "image/png")}).json()
    assert api.get(f"/api/v1/assets/{asset['id']}/thumbnail").status_code == 404
