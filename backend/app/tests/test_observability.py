"""Phase 4: standard error format, request IDs, readiness and Prometheus metrics."""

import logging

from fastapi.testclient import TestClient

from app.core import config as config_module
from app.core.observability import RequestIdFilter, new_request_id, request_id_var
from app.main import app

client = TestClient(app)


def test_404_uses_standard_error_format_and_request_id():
    res = client.get("/api/v1/jobs/does-not-exist")
    body = res.json()
    assert res.status_code == 404
    assert body["detail"] == "Job not found"  # backward compatible key
    assert body["error"]["code"] == "NOT_FOUND"
    assert body["error"]["message"] == "Job not found"
    assert body["error"]["request_id"] == res.headers["X-Request-ID"]


def test_validation_error_lists_fields():
    res = client.post("/api/v1/auth/login", json={"email": "a@b.co"})  # password missing
    body = res.json()
    assert res.status_code == 422
    assert body["error"]["code"] == "VALIDATION_ERROR"
    assert any(f["field"].endswith("password") for f in body["error"]["fields"])
    assert isinstance(body["detail"], list)  # FastAPI's per-field list is kept


def test_client_request_id_is_reused_when_safe():
    res = client.get("/health", headers={"X-Request-ID": "trace-abc_123"})
    assert res.headers["X-Request-ID"] == "trace-abc_123"


def test_unsafe_request_id_is_replaced():
    assert new_request_id("bad id with spaces\n") != "bad id with spaces\n"
    assert len(new_request_id(None)) == 32
    assert new_request_id("x" * 65) != "x" * 65


def test_log_records_carry_the_request_id():
    record = logging.LogRecord("t", logging.INFO, __file__, 1, "msg", None, None)
    token = request_id_var.set("rid-42")
    try:
        RequestIdFilter().filter(record)
    finally:
        request_id_var.reset(token)
    assert record.request_id == "rid-42"


def test_health_contract_unchanged():
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}


def test_readiness_reports_checks_and_engines():
    body = client.get("/health/ready").json()
    assert body["status"] == "ok"
    assert body["checks"]["database"]["ok"] is True
    assert "ffmpeg" in body["engines"]
    assert body["version"]


def test_readiness_reports_the_deployed_commit(monkeypatch):
    monkeypatch.delenv("GIT_COMMIT", raising=False)
    monkeypatch.setenv("RENDER_GIT_COMMIT", "0123456789abcdef0123")
    assert client.get("/health/ready").json()["commit"] == "0123456789ab"
    monkeypatch.setenv("GIT_COMMIT", "fedcba9876543210")
    assert client.get("/health/ready").json()["commit"] == "fedcba987654"
    monkeypatch.delenv("GIT_COMMIT")
    monkeypatch.delenv("RENDER_GIT_COMMIT")
    assert client.get("/health/ready").json()["commit"] == ""


def test_metrics_expose_http_and_queue_series():
    client.get("/api/v1/conversions")  # generate at least one observed request
    text = client.get("/metrics").text
    assert 'mtk_http_requests_total{method="GET",route="/api/v1/conversions",status="200"}' in text
    assert "mtk_http_request_duration_seconds_bucket" in text
    assert 'mtk_jobs_in_state{status="queued"}' in text
    # Route templates, never raw ids, keep label cardinality bounded.
    client.get("/api/v1/jobs/some-random-id")
    assert "some-random-id" not in client.get("/metrics").text


def test_metrics_token_protects_endpoint(monkeypatch):
    monkeypatch.setattr(config_module.settings, "METRICS_TOKEN", "s3cret-token")
    assert client.get("/metrics").status_code == 401
    assert client.get("/metrics", headers={"Authorization": "Bearer s3cret-token"}).status_code == 200


def test_job_metrics_recorded_by_worker(worker):
    res = client.post(
        "/api/v1/jobs",
        json={"tool": "idea_to_storyboard", "params_json": {"concept": "A lighthouse keeper's quiet winter night"}},
    )
    assert res.status_code == 200
    worker.drain()
    text = client.get("/metrics").text
    assert 'mtk_jobs_total{status="succeeded",tool="idea_to_storyboard"}' in text
    assert 'mtk_job_duration_seconds_count{tool="idea_to_storyboard"}' in text


def test_rate_limit_uses_error_format_and_retry_after(monkeypatch):
    from app.api.v1 import auth as auth_module

    monkeypatch.setattr(auth_module.limiter, "hit", lambda *_args: False)
    res = client.post("/api/v1/auth/login", json={"email": "a@b.co", "password": "whatever-123"})
    assert res.status_code == 429
    assert res.json()["error"]["code"] == "RATE_LIMITED"
    assert res.headers["Retry-After"] == "900"
