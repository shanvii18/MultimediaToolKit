"""Phase 7: S3 storage start-up check, development fallback, readiness, presigned URL expiry (moto, no network)."""

from __future__ import annotations

import io
from urllib.parse import parse_qs, urlparse

import boto3
import pytest
from botocore.config import Config
from botocore.exceptions import ClientError
from fastapi.testclient import TestClient
from moto import mock_aws

from app.core import config as config_module
from app.main import app
from app.services import storage_service as storage_module
from app.services.storage_service import LocalStorageBackend, S3StorageBackend, build_backend

settings = config_module.settings
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def _client():
    return boto3.client(
        "s3",
        region_name="us-east-1",
        aws_access_key_id="test",
        aws_secret_access_key="test",
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
    )


@pytest.fixture
def s3():
    with mock_aws():
        client = _client()
        client.create_bucket(Bucket="mtk-media")
        yield S3StorageBackend(bucket="mtk-media", key_prefix="mtk/", client=client), client


def test_check_passes_for_a_reachable_bucket(s3):
    backend, _ = s3
    backend.check()


def test_check_fails_for_a_missing_bucket_and_can_create_it():
    with mock_aws():
        client = _client()
        backend = S3StorageBackend(bucket="not-there-yet", client=client)
        with pytest.raises(ClientError):
            backend.check()
        backend.check(create=True)  # LocalStack / moto in development
        backend.check()
        assert "not-there-yet" in [b["Name"] for b in client.list_buckets()["Buckets"]]


@pytest.fixture
def unreachable_s3(monkeypatch):
    for name, value in {
        "STORAGE_BACKEND": "s3",
        "S3_BUCKET": "mtk-media",
        "S3_ENDPOINT_URL": "http://127.0.0.1:1",  # nothing listens here
        "S3_ACCESS_KEY_ID": "test",
        "S3_SECRET_ACCESS_KEY": "test",
        "S3_REGION": "us-east-1",
    }.items():
        monkeypatch.setattr(settings, name, value)


def test_development_falls_back_to_local_disk_when_s3_is_down(unreachable_s3, monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_FALLBACK_LOCAL", True)
    assert isinstance(build_backend(), LocalStorageBackend)


def test_without_fallback_s3_stays_selected_and_errors_surface(unreachable_s3, monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_FALLBACK_LOCAL", False)
    backend = build_backend()
    assert isinstance(backend, S3StorageBackend)
    with pytest.raises(Exception):  # noqa: B017 - any connection error
        backend.check()


def test_fallback_is_ignored_outside_development(unreachable_s3, monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_FALLBACK_LOCAL", True)
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    assert isinstance(build_backend(), S3StorageBackend)  # never silently write to an ephemeral disk in prod


def test_readiness_reports_storage(s3, monkeypatch):
    backend, client = s3
    monkeypatch.setattr(storage_module.storage_service, "backend", backend)
    api = TestClient(app)
    ok = api.get("/health/ready")
    assert ok.status_code == 200
    assert ok.json()["checks"]["storage"]["ok"] is True and ok.json()["checks"]["storage"]["backend"] == "s3"

    client.delete_bucket(Bucket="mtk-media")
    down = api.get("/health/ready")
    assert down.status_code == 503 and down.json()["checks"]["storage"]["ok"] is False
    assert api.get("/health").status_code == 200  # liveness stays green: restarting would not fix storage


def test_presigned_download_expires_after_the_configured_ttl(s3, monkeypatch):
    backend, _ = s3
    monkeypatch.setattr(storage_module.storage_service, "backend", backend)
    monkeypatch.setattr(settings, "S3_PRESIGN_TTL_SECONDS", 120)
    api = TestClient(app)
    asset = api.post("/api/v1/media", files={"file": ("photo.png", io.BytesIO(PNG), "image/png")}).json()
    location = api.get(asset["download_url"], follow_redirects=False).headers["location"]
    query = parse_qs(urlparse(location).query)
    assert query["X-Amz-Expires"] == ["120"]
    assert query["response-content-disposition"][0].startswith("attachment")


def test_local_backend_check(tmp_path):
    LocalStorageBackend(str(tmp_path / "store")).check()
