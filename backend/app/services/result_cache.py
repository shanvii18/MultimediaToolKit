"""
Result cache: identical conversion requests reuse the earlier result instead of re-processing.

Key   = SHA-256 of (user id, conversion id, validated params, SHA-256 of every input file).
Value = id of the succeeded job that produced the result, stored in Redis with a TTL.

On a hit the API creates a new job that is *already succeeded* and links it to the same output
assets, so the client sees a normal job and the worker does no work. The database stays the
source of truth: a hit is only used when the source job still succeeded and all its output files
still exist; otherwise the entry is dropped and the job is processed normally.

Redis is an optimisation, never a dependency: when it is not configured or unreachable the lookup
falls back to the jobs table (``jobs.cache_key`` is stored on every job), so single-service hosts
without Redis (Render Free) still answer repeated requests instantly. A failed Redis connection is
retried at most every ``_RETRY_SECONDS``.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from app.core.config import settings
from app.core.observability import CACHE_EVENTS

if TYPE_CHECKING:
    from redis import Redis
    from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

KEY_PREFIX = "mtk:result:"
KEY_VERSION = 1  # bump when engine output changes so old entries are ignored
_RETRY_SECONDS = 30.0

_client: Redis | None = None
_last_failure: float = 0.0


def cache_key(
    user_id: str | None, tool: str, params: dict[str, Any], input_checksums: Sequence[str | None]
) -> str | None:
    """Deterministic key for a request, or None when it cannot be cached (an input has no checksum)."""
    if any(not c for c in input_checksums):
        return None
    material = json.dumps(
        {"v": KEY_VERSION, "user": user_id, "tool": tool, "params": params, "inputs": list(input_checksums)},
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def _redis() -> Redis | None:
    """Shared Redis client, or None when the cache is disabled or Redis is unreachable."""
    global _client, _last_failure
    if not settings.result_cache_enabled:
        return None
    if _client is not None:
        return _client
    if time.monotonic() - _last_failure < _RETRY_SECONDS:
        return None
    try:
        import redis

        client = redis.Redis.from_url(settings.REDIS_URL, socket_connect_timeout=1, socket_timeout=2)
        client.ping()
        _client = client
    except Exception as exc:  # noqa: BLE001 - the cache must never break job submission
        _last_failure = time.monotonic()
        logger.warning("Result cache disabled for %.0f s: Redis unavailable (%s).", _RETRY_SECONDS, type(exc).__name__)
        return None
    return _client


def lookup(key: str, client: Redis | None = None) -> str | None:
    """Job id stored for ``key`` (None on miss or error)."""
    client = client or _redis()
    if client is None:
        return None
    try:
        value = client.get(KEY_PREFIX + key)
    except Exception:  # noqa: BLE001
        return None
    if value is None:
        return None
    return value.decode() if isinstance(value, bytes) else str(value)


def find(db: Session, key: str, user_id: str | None) -> str | None:
    """Redis when it is in use (authoritative), otherwise the jobs table."""
    client = _redis()
    if client is not None:
        return lookup(key, client)
    return lookup_db(db, key, user_id)


def lookup_db(db: Session, key: str, user_id: str | None) -> str | None:
    """Most recent succeeded job of ``user_id`` with this key inside the TTL (fallback when Redis is absent)."""
    from datetime import timedelta

    from app.core.clock import utcnow
    from app.models.entities import Job

    try:
        row = (
            db.query(Job.id)
            .filter(
                Job.user_id == user_id,
                Job.cache_key == key,
                Job.status == "succeeded",
                Job.completed_at >= utcnow() - timedelta(seconds=settings.RESULT_CACHE_TTL_SECONDS),
            )
            .order_by(Job.completed_at.desc())
            .first()
        )
    except Exception:  # noqa: BLE001 - the cache must never break job submission
        logger.warning("Result cache database lookup failed.", exc_info=True)
        return None
    return row[0] if row else None


def remember(key: str | None, job_id: str, client: Redis | None = None) -> bool:
    """Store ``job_id`` as the result for ``key`` with the configured TTL."""
    if not key:
        return False
    client = client or _redis()
    if client is None:
        return False
    try:
        client.set(KEY_PREFIX + key, job_id, ex=settings.RESULT_CACHE_TTL_SECONDS)
        return True
    except Exception:  # noqa: BLE001
        return False


def forget(key: str, client: Redis | None = None) -> None:
    """Drop a stale entry (source job or its files are gone)."""
    client = client or _redis()
    if client is None:
        return
    try:
        client.delete(KEY_PREFIX + key)
    except Exception:  # noqa: BLE001
        return


def record(outcome: str) -> None:
    """Count a cache decision: hit, miss, stale or bypass."""
    CACHE_EVENTS.labels(outcome=outcome).inc()


def reset_for_tests() -> None:
    global _client, _last_failure
    _client, _last_failure = None, 0.0
