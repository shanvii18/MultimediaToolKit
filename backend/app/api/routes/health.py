"""Health and monitoring endpoints.

- ``GET /health``        liveness + database: ``{"status": "ok"}`` (exact contract kept for uptime monitors).
- ``GET /health/ready``  readiness detail: database, Redis (if used), engines, version, deployed commit.
- ``GET /metrics``       Prometheus text format (optionally protected by ``METRICS_TOKEN``).
"""

import hmac
import logging
import os
import time
from typing import Any

from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy import func, select, text

from app.core import database
from app.core.config import settings
from app.core.observability import QUEUE_DEPTH
from app.models.entities import Job
from app.services.storage_service import storage_service

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Health"])


def _database_ok() -> bool:
    try:
        with database.engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception as e:  # noqa: BLE001 - any failure means "not reachable"
        logger.error("Health check: database unreachable (%s)", type(e).__name__)
        return False


@router.get("/health", response_model=None)
def health_check() -> dict[str, str] | JSONResponse:
    """Liveness + database. 200 ``{"status":"ok"}``; 503 when the database is unreachable."""
    if not _database_ok():
        return JSONResponse(status_code=503, content={"status": "error", "database": "unreachable"})
    return {"status": "ok"}


@router.get("/health/ready", response_model=None)
def readiness() -> dict[str, Any] | JSONResponse:
    """Readiness detail for operators: each dependency with its latency, plus engine availability."""
    from app.engines.availability import engine_status
    from app.services.job_queue import _redis

    checks: dict[str, Any] = {}
    t = time.perf_counter()
    db_ok = _database_ok()
    checks["database"] = {"ok": db_ok, "ms": round((time.perf_counter() - t) * 1000, 1)}
    if settings.QUEUE_NOTIFY_REDIS:
        t = time.perf_counter()
        client = _redis()
        checks["redis"] = {"ok": client is not None, "ms": round((time.perf_counter() - t) * 1000, 1)}
    t = time.perf_counter()
    storage_ok = _storage_ok()
    checks["storage"] = {
        "ok": storage_ok,
        "backend": storage_service.backend.name,
        "ms": round((time.perf_counter() - t) * 1000, 1),
    }
    engines = {name: reason is None for name, reason in engine_status().items()}
    ready = db_ok and storage_ok
    body = {
        "status": "ok" if ready else "error",
        "version": settings.APP_VERSION,
        "commit": deployed_commit(),
        "checks": checks,
        "engines": engines,
    }
    return body if ready else JSONResponse(status_code=503, content=body)


def deployed_commit() -> str:
    """Short SHA of the running build, so a deploy can wait for *this* version (not the old one) to be live.

    Render sets RENDER_GIT_COMMIT; GIT_COMMIT works elsewhere (e.g. a Docker build arg). Empty when unknown.
    """
    return (os.environ.get("GIT_COMMIT") or os.environ.get("RENDER_GIT_COMMIT") or "")[:12]


def _storage_ok() -> bool:
    try:
        storage_service.backend.check()
        return True
    except Exception as e:  # noqa: BLE001 - any failure means "not usable"
        logger.error("Readiness: storage unavailable (%s)", type(e).__name__)
        return False


def _sample_queue_depth() -> None:
    """Refresh the per-status job gauge from the database (cheap GROUP BY on an indexed column)."""
    try:
        with database.SessionLocal() as db:
            counts = dict(db.execute(select(Job.status, func.count()).group_by(Job.status)).all())
        for status in ("queued", "running", "succeeded", "failed"):
            QUEUE_DEPTH.labels(status).set(counts.get(status, 0))
    except Exception as e:  # noqa: BLE001 - metrics must never break the endpoint
        logger.warning("Could not sample queue depth (%s)", type(e).__name__)


@router.get("/metrics", include_in_schema=False)
def metrics(authorization: str | None = Header(None)) -> Response:
    """Prometheus scrape endpoint."""
    if settings.METRICS_TOKEN:
        supplied = (authorization or "").removeprefix("Bearer ").strip()
        if not hmac.compare_digest(supplied, settings.METRICS_TOKEN):
            raise HTTPException(status_code=401, detail="Metrics token required.")
    _sample_queue_depth()
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
