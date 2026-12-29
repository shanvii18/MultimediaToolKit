"""One error format for every API error.

Every error response body looks like::

    {
      "detail": "Job not found",                    # kept for existing clients (FastAPI's default key)
      "error": {
        "code": "NOT_FOUND",                        # stable, machine-readable
        "message": "Job not found",                 # human-readable
        "request_id": "4f1c…"                       # same as the X-Request-ID header; quote it in bug reports
      }
    }

Validation errors (422) keep FastAPI's per-field list in ``detail`` and add ``error.fields``.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.observability import REQUEST_ID_HEADER, request_id_var

logger = logging.getLogger(__name__)

STATUS_CODES: dict[int, str] = {
    400: "BAD_REQUEST",
    401: "UNAUTHORIZED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
    409: "CONFLICT",
    410: "GONE",
    413: "PAYLOAD_TOO_LARGE",
    415: "UNSUPPORTED_MEDIA_TYPE",
    422: "VALIDATION_ERROR",
    429: "RATE_LIMITED",
    500: "SERVER_ERROR",
    503: "SERVICE_UNAVAILABLE",
}


def error_body(status: int, message: str, detail: Any = None, **extra: Any) -> dict[str, Any]:
    """Build the standard error body for ``status``."""
    error: dict[str, Any] = {
        "code": STATUS_CODES.get(status, f"HTTP_{status}"),
        "message": message,
        "request_id": request_id_var.get(),
    }
    error.update(extra)
    return {"detail": message if detail is None else detail, "error": error}


def _response(status: int, body: dict[str, Any], headers: Mapping[str, str] | None = None) -> JSONResponse:
    merged = dict(headers or {})
    merged[REQUEST_ID_HEADER] = request_id_var.get()
    return JSONResponse(status_code=status, content=body, headers=merged)


async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    message = exc.detail if isinstance(exc.detail, str) else "Request failed."
    detail = exc.detail if not isinstance(exc.detail, str) else None
    return _response(exc.status_code, error_body(exc.status_code, message, detail), exc.headers)


async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    fields = [{"field": ".".join(str(p) for p in e.get("loc", ())), "message": e.get("msg", "")} for e in exc.errors()]
    first = fields[0]["message"] if fields else "Invalid request."
    return _response(422, error_body(422, f"Invalid request: {first}", detail=exc.errors(), fields=fields))


def unhandled_error_response() -> JSONResponse:
    """500 body for unexpected exceptions (the traceback goes to the log with the request ID)."""
    body = error_body(500, "Internal server error. Please try again.")
    body["error_code"] = body["error"]["code"]  # pre-1.1 top-level key, kept for existing clients
    return _response(500, body)


async def guest_policy_handler(request: Request, exc: Exception) -> JSONResponse:
    """A guest hit a limit: the usual error body plus a stable ``reason`` the frontend turns into a sign-up prompt."""
    from app.services.guests import GuestPolicyError

    assert isinstance(exc, GuestPolicyError)
    return _response(exc.status_code, error_body(exc.status_code, exc.message, reason=exc.reason))


async def lecture_error_handler(request: Request, exc: Exception) -> JSONResponse:
    """Lecture to Notes: a clear message plus a stable ``reason`` (private video, quota used up, ...)."""
    from app.services.lectures.errors import LectureError

    assert isinstance(exc, LectureError)
    return _response(exc.status_code, error_body(exc.status_code, exc.message, reason=exc.reason))


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, validation_exception_handler)  # type: ignore[arg-type]
    from app.services.guests import GuestPolicyError

    app.add_exception_handler(GuestPolicyError, guest_policy_handler)
    from app.services.lectures.errors import LectureError

    app.add_exception_handler(LectureError, lecture_error_handler)
