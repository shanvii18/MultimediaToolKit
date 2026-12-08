"""Observability: request IDs, structured (JSON) logging and Prometheus metrics.

- Every HTTP request gets an ID (the client's ``X-Request-ID`` if it is safe, otherwise a new one).
  It is stored in a ``ContextVar`` so every log line written while handling the request carries it,
  and it is echoed back in the ``X-Request-ID`` response header and in error bodies.
- ``LOG_FORMAT=json`` (default outside development) writes one JSON object per line, which log
  platforms (Azure Monitor, Render, Grafana Loki) can search by field.
- Prometheus metrics are exposed at ``/metrics`` by the API. A standalone worker exposes its own
  metrics on ``WORKER_METRICS_PORT`` because Prometheus counters live in process memory.
"""

from __future__ import annotations

import logging
import re
import sys
import time
import uuid
from collections.abc import Awaitable, Callable
from contextvars import ContextVar

from prometheus_client import Counter, Gauge, Histogram
from pythonjsonlogger.json import JsonFormatter
from starlette.requests import Request
from starlette.responses import Response

REQUEST_ID_HEADER = "X-Request-ID"
_SAFE_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
request_id_var: ContextVar[str] = ContextVar("request_id", default="-")

# ---------------------------------------------------------------- metrics
# Route *templates* (e.g. /api/v1/jobs/{job_id}) are used as labels, never raw paths, so the
# number of time series stays small no matter how many job ids exist.
HTTP_REQUESTS = Counter("mtk_http_requests_total", "HTTP requests", ["method", "route", "status"])
HTTP_LATENCY = Histogram(
    "mtk_http_request_duration_seconds",
    "HTTP request latency",
    ["method", "route"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10),
)
JOBS_FINISHED = Counter("mtk_jobs_total", "Finished conversion jobs", ["tool", "status"])
JOB_DURATION = Histogram(
    "mtk_job_duration_seconds",
    "Conversion job processing time (started -> finished)",
    ["tool"],
    buckets=(0.5, 1, 2, 5, 10, 20, 30, 60, 120, 300, 600),
)
JOB_PEAK_MEMORY = Histogram(
    "mtk_job_peak_memory_mb",
    "Peak memory of an isolated job (MB)",
    ["tool"],
    buckets=(50, 100, 200, 300, 400, 500, 750, 1000, 2000),
)
QUEUE_DEPTH = Gauge("mtk_jobs_in_state", "Jobs currently in a state (sampled on scrape)", ["status"])
CACHE_EVENTS = Counter("mtk_result_cache_total", "Result cache lookups", ["outcome"])
# login_ok, login_failed, signup, refresh, refresh_reuse, logout, password_reset_requested, password_reset, ...
AUTH_EVENTS = Counter("mtk_auth_events_total", "Authentication events", ["event"])


def new_request_id(incoming: str | None) -> str:
    """Reuse a well-formed client/proxy request ID (end-to-end tracing), otherwise make one."""
    if incoming and _SAFE_REQUEST_ID.match(incoming):
        return incoming
    return uuid.uuid4().hex


async def request_context_middleware(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    """Assign the request ID, time the request, and record HTTP metrics."""
    rid = new_request_id(request.headers.get(REQUEST_ID_HEADER))
    token = request_id_var.set(rid)
    start = time.perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        response.headers[REQUEST_ID_HEADER] = rid
        return response
    finally:
        elapsed = time.perf_counter() - start
        route = request.scope.get("route")
        template = getattr(route, "path", None) or "unmatched"
        if template != "/metrics":
            HTTP_REQUESTS.labels(request.method, template, str(status)).inc()
            HTTP_LATENCY.labels(request.method, template).observe(elapsed)
        if template not in ("/health", "/metrics"):
            logging.getLogger("mtk.access").info(
                "%s %s %s %.1fms",
                request.method,
                template,
                status,
                elapsed * 1000,
                extra={"method": request.method, "route": template, "status": status, "ms": round(elapsed * 1000, 1)},
            )
        request_id_var.reset(token)


# ---------------------------------------------------------------- logging
class RequestIdFilter(logging.Filter):
    """Attach the current request ID to every log record (``-`` outside a request)."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_var.get()
        return True


def setup_logging(fmt: str = "text", level: str = "INFO") -> None:
    """Configure the root logger once: JSON lines or readable text, both with request IDs."""
    handler = logging.StreamHandler(sys.stdout)
    handler.addFilter(RequestIdFilter())
    if fmt == "json":
        handler.setFormatter(
            JsonFormatter(
                "%(asctime)s %(levelname)s %(name)s %(message)s %(request_id)s",
                rename_fields={"asctime": "time", "levelname": "level", "name": "logger"},
            )
        )
    else:
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s [%(request_id)s] %(name)s: %(message)s"))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level.upper())
    # Our own access log replaces uvicorn's (which has no request ID).
    logging.getLogger("uvicorn.access").disabled = True
