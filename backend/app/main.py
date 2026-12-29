"""FastAPI application: middleware, error handlers, routers and the optional embedded worker."""

import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response

from app.api.errors import register_error_handlers, unhandled_error_response
from app.api.routes.health import router as health_router
from app.api.v1.admin import router as admin_router
from app.api.v1.auth import router as auth_router
from app.api.v1.router import router as api_v1_router
from app.api.v1.study import router as study_router
from app.api.v1.visits import router as visits_router
from app.core.config import settings
from app.core.keepalive import KeepAlive, parse_hours, resolve_url
from app.core.migrations import upgrade_database
from app.core.observability import REQUEST_ID_HEADER, request_context_middleware, setup_logging
from app.core.telemetry import instrument_app, setup_azure_monitor

setup_logging(settings.effective_log_format, settings.LOG_LEVEL)
logger = logging.getLogger(__name__)
# Application Insights tracing (no-op unless APPLICATIONINSIGHTS_CONNECTION_STRING is set).
TRACING = setup_azure_monitor()

# Bring the database schema to the latest Alembic revision before serving requests.
upgrade_database()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Start the embedded job worker (if enabled) with the app, and stop it on shutdown."""
    worker = None
    if settings.EMBEDDED_WORKER:
        # Single-service deployments (local dev, Render Free): run the durable job worker
        # in a background thread of the API process. Jobs live in the database, so a
        # restart only pauses them; stale ones are recovered automatically.
        from app.worker.runner import JobWorker, default_worker_id

        worker = JobWorker(default_worker_id("embedded"))
        worker.start_in_background()
    keepalive = None
    keepalive_url = resolve_url(settings.KEEPALIVE_URL)
    if keepalive_url:
        keepalive = KeepAlive(
            keepalive_url, settings.KEEPALIVE_INTERVAL_SECONDS, parse_hours(settings.KEEPALIVE_HOURS_UTC)
        )
        keepalive.start()
    try:
        yield
    finally:
        if keepalive:
            keepalive.stop()
        if worker:
            worker.stop()


OPENAPI_TAGS = [
    {
        "name": "Authentication",
        "description": "Email + password accounts. Sign-in returns a 15-minute JWT access token (Bearer) and sets "
        "a rotating refresh token in an httpOnly cookie; `/refresh` needs the `X-CSRF-Token` header.",
    },
    {"name": "Admin", "description": "Administrator-only: users, roles, forced sign-out, stats."},
    {"name": "MultimediaToolKit API v1", "description": "Projects, media uploads, conversion jobs and downloads."},
    {"name": "Health", "description": "Liveness (`/health`), readiness (`/health/ready`) and Prometheus `/metrics`."},
]

app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.APP_VERSION,
    description=(
        "Convert between text, image, audio, video and animation (20 directed conversions).\n\n"
        "**Auth:** send `Authorization: Bearer <token>` (from `/api/v1/auth/login`).\n\n"
        "**Errors** always use one format: `{detail, error: {code, message, request_id}}`; the same request ID "
        "is in the `X-Request-ID` response header.\n\n"
        "**Rate limits** (per server instance, HTTP 429): sign-up "
        f"{settings.SIGNUP_RATE_LIMIT_PER_HOUR}/hour per IP; sign-in {settings.LOGIN_RATE_LIMIT_PER_15_MIN}/15 min "
        f"per email and {settings.LOGIN_RATE_LIMIT_PER_15_MIN * 3}/15 min per IP."
    ),
    docs_url="/docs",
    openapi_url="/openapi.json",
    openapi_tags=OPENAPI_TAGS,
    lifespan=lifespan,
)
register_error_handlers(app)


# Middleware order: the LAST one added runs FIRST. Requests pass CORS -> request context -> error guard -> app.
@app.middleware("http")
async def unhandled_errors_as_json(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    """Turn unexpected exceptions into the standard JSON 500 *inside* the CORS middleware.

    Starlette's default handler answers outside CORSMiddleware, so the browser hides the real
    status behind a generic "Failed to fetch". With this, the frontend sees a proper 500.
    """
    try:
        return await call_next(request)
    except Exception:
        logger.exception("Unhandled error on %s %s", request.method, request.url.path)
        return unhandled_error_response()


app.middleware("http")(request_context_middleware)

# The data API authenticates with the Authorization header. The refresh cookie is only used on
# /api/v1/auth/* through the same-origin frontend proxy (Next.js rewrites), so credentialed
# cross-origin requests are still never needed or allowed.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_origin_regex=settings.ALLOWED_ORIGIN_REGEX or None,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=[
        "Authorization",
        "Content-Type",
        "X-Access-Key",
        "Idempotency-Key",
        "Cache-Control",
        "X-CSRF-Token",
        REQUEST_ID_HEADER,
    ],
    expose_headers=["Content-Disposition", REQUEST_ID_HEADER],
)

app.include_router(health_router)
app.include_router(api_v1_router)
app.include_router(auth_router)
app.include_router(admin_router)
app.include_router(visits_router)
app.include_router(study_router)

if TRACING:
    instrument_app(app)


@app.get("/", tags=["Health"])
def root() -> dict[str, str]:
    """Service banner with links to docs and health."""
    return {
        "service": settings.PROJECT_NAME,
        "version": settings.APP_VERSION,
        "status": "online",
        "documentation": "/docs",
        "health": "/health",
        "api_v1": "/api/v1",
    }
