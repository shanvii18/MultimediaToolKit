"""Public email + password accounts: sign up, sign in, refresh, sign out, password reset and change.

Tokens (see ``app/services/auth_sessions.py``):

* the **access token** (15-minute JWT) is returned in the JSON body; the browser keeps it in memory and
  sends it as ``Authorization: Bearer``. Header-borne credentials are never sent automatically by the
  browser, so the data API needs no CSRF protection;
* the **refresh token** lives only in the ``mtk_refresh`` httpOnly cookie (path ``/api/v1/auth``), so page
  scripts (and XSS) cannot read it. The two endpoints that accept it (``/refresh``, ``/logout``) also need
  the ``X-CSRF-Token`` header to match the readable ``mtk_csrf`` cookie (double-submit), which a
  cross-site form or link cannot do.
"""

from __future__ import annotations

import hmac
import logging
import re
import secrets
import threading
import time
from collections import defaultdict, deque
from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, Cookie, Depends, Header, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, resolve_user
from app.api.errors import error_body
from app.core.clock import utcnow
from app.core.config import settings
from app.core.database import get_db
from app.core.observability import AUTH_EVENTS, REQUEST_ID_HEADER, request_id_var
from app.core.passwords import hash_password, password_problem, verify_password
from app.core.security import DEV_USER_EMAIL, revoke_token
from app.models.entities import AuthSession, User
from app.services import auth_sessions, guests, mailer
from app.services.auth_sessions import AuthError, IssuedTokens

router = APIRouter(prefix="/api/v1/auth", tags=["Authentication"])
logger = logging.getLogger(__name__)

EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$")
REFRESH_COOKIE = "mtk_refresh"
CSRF_COOKIE = "mtk_csrf"
CSRF_HEADER = "X-CSRF-Token"
REFRESH_COOKIE_PATH = "/api/v1/auth"


class Credentials(BaseModel):
    email: str = Field(..., max_length=255)
    password: str = Field(..., max_length=256)


class ForgotPassword(BaseModel):
    email: str = Field(..., max_length=255)


class ResetPassword(BaseModel):
    token: str = Field(..., min_length=10, max_length=256)
    password: str = Field(..., max_length=256)


class ChangePassword(BaseModel):
    current_password: str = Field(..., max_length=256)
    new_password: str = Field(..., max_length=256)


class AuthUser(BaseModel):
    id: str
    email: str
    role: str


class AuthResponse(BaseModel):
    access_token: str = Field(..., description="JWT for the Authorization: Bearer header (keep in memory).")
    token_type: str = "bearer"  # noqa: S105 - OAuth2 token type name, not a secret
    expires_in: int = Field(..., description="Seconds until the access token expires.")
    expires_at: str
    token: str = Field(..., description="Deprecated alias of access_token (older clients).")
    user: AuthUser


class Message(BaseModel):
    detail: str


class GuestStart(BaseModel):
    visitor_id: str | None = Field(None, max_length=64)


# ---------------- tiny in-memory rate limiter (single instance; resets on restart) ----------------
class RateLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def hit(self, key: str, limit: int, window_seconds: int) -> bool:
        """Record an attempt; False when the key exceeded ``limit`` attempts within the window."""
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and now - q[0] > window_seconds:
                q.popleft()
            if len(q) >= limit:
                return False
            q.append(now)
            return True

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


limiter = RateLimiter()


def client_ip(request: Request) -> str:
    for header in ("cf-connecting-ip", "true-client-ip"):
        if request.headers.get(header):
            return request.headers[header].strip()
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _throttle(key: str, limit: int, window: int) -> None:
    if not limiter.hit(key, limit, window):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many attempts. Please wait a few minutes and try again.",
            headers={"Retry-After": str(window)},  # upper bound: the whole window
        )


def _normalise_email(raw: str) -> str:
    email = raw.strip().lower()
    if not EMAIL_RE.match(email) or email == DEV_USER_EMAIL:
        raise HTTPException(status_code=422, detail="Please enter a valid email address.")
    return email


def _iso(dt: datetime) -> str:
    return dt.isoformat() + "Z"


# ---------------- cookies ----------------
def _cookie_flags() -> dict[str, object]:
    return {"secure": settings.cookie_secure, "samesite": settings.COOKIE_SAMESITE.strip().lower()}


def _set_session_cookies(response: Response, issued: IssuedTokens) -> None:
    max_age = max(1, int((issued.session.expires_at - utcnow()).total_seconds()))
    response.set_cookie(
        REFRESH_COOKIE,
        issued.refresh_token,
        max_age=max_age,
        path=REFRESH_COOKIE_PATH,
        httponly=True,
        **_cookie_flags(),  # type: ignore[arg-type]
    )
    # Readable by the page on purpose: the double-submit CSRF value, and a hint that a session exists.
    response.set_cookie(
        CSRF_COOKIE,
        secrets.token_urlsafe(24),
        max_age=max_age,
        path="/",
        httponly=False,
        **_cookie_flags(),  # type: ignore[arg-type]
    )


def _clear_session_cookies(response: Response) -> None:
    response.delete_cookie(REFRESH_COOKIE, path=REFRESH_COOKIE_PATH, httponly=True, **_cookie_flags())  # type: ignore[arg-type]
    response.delete_cookie(CSRF_COOKIE, path="/", **_cookie_flags())  # type: ignore[arg-type]


def _require_csrf(request: Request) -> None:
    cookie = request.cookies.get(CSRF_COOKIE) or ""
    header = request.headers.get(CSRF_HEADER) or ""
    if not cookie or not header or not hmac.compare_digest(cookie, header):
        raise HTTPException(status_code=403, detail="Missing or invalid CSRF token. Reload the page and try again.")


def _issue(response: Response, issued: IssuedTokens) -> AuthResponse:
    _set_session_cookies(response, issued)
    response.headers["Cache-Control"] = "no-store"
    user = issued.user
    return AuthResponse(
        access_token=issued.access_token,
        expires_in=settings.ACCESS_TOKEN_TTL_SECONDS,
        expires_at=_iso(issued.access_expires_at),
        token=issued.access_token,
        user=AuthUser(id=user.id, email=user.email, role=user.role),
    )


def _start(db: Session, user: User, request: Request, response: Response) -> AuthResponse:
    issued = auth_sessions.start_session(db, user, request.headers.get("user-agent"), client_ip(request))
    return _issue(response, issued)


def _calling_guest(db: Session, authorization: str | None) -> User | None:
    """The guest account behind this request's Bearer token, if any (a stale token is simply ignored)."""
    if not authorization:
        return None
    try:
        user = resolve_user(db, authorization, None)
    except HTTPException:
        return None
    return user if guests.is_guest(user) else None


# ---------------- endpoints ----------------
@router.post("/guest", status_code=201, response_model=AuthResponse)
def start_guest(
    request: Request, response: Response, body: GuestStart | None = None, db: Session = Depends(get_db)
) -> AuthResponse:
    """Try the site without an account: a private guest account with a small allowance (see services/guests.py)."""
    _throttle(f"guest:{client_ip(request)}", settings.GUEST_ACCOUNTS_PER_IP_PER_HOUR, 3600)
    guest = guests.create_guest(db, body.visitor_id if body else None)
    AUTH_EVENTS.labels(event="guest_start").inc()
    return _start(db, guest, request, response)


@router.post("/signup", status_code=201, response_model=AuthResponse)
def signup(
    body: Credentials,
    request: Request,
    response: Response,
    authorization: str | None = Header(None),
    db: Session = Depends(get_db),
) -> AuthResponse:
    """Create an account (rate-limited per IP) and sign it in.

    Called from a guest session, the guest account itself becomes the new account, so its conversions stay."""
    _throttle(f"signup:{client_ip(request)}", settings.SIGNUP_RATE_LIMIT_PER_HOUR, 3600)
    email = _normalise_email(body.email)
    problem = password_problem(body.password)
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    if db.query(User).filter(User.email == email).first():
        # Accounts created before passwords existed are never claimable by sign-up (no takeover).
        raise HTTPException(status_code=409, detail="An account with this email already exists. Please sign in.")
    guest = _calling_guest(db, authorization)
    if guest is not None:
        user = guest
        user.email, user.role, user.password_hash = email, "user", hash_password(body.password)
        auth_sessions.revoke_all_sessions(db, guest.id, "guest_upgraded")
    else:
        user = User(email=email, role="user", password_hash=hash_password(body.password))
        db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409, detail="An account with this email already exists. Please sign in."
        ) from None
    db.refresh(user)
    AUTH_EVENTS.labels(event="signup").inc()
    return _start(db, user, request, response)


@router.post("/login", response_model=AuthResponse)
def login(
    body: Credentials,
    request: Request,
    response: Response,
    authorization: str | None = Header(None),
    db: Session = Depends(get_db),
) -> AuthResponse:
    """Sign in (rate-limited per IP and per email). Unknown emails cost the same time as wrong passwords."""
    ip = client_ip(request)
    email = body.email.strip().lower()
    _throttle(f"login-ip:{ip}", settings.LOGIN_RATE_LIMIT_PER_15_MIN * 3, 900)
    _throttle(f"login-email:{email}", settings.LOGIN_RATE_LIMIT_PER_15_MIN, 900)
    user = db.query(User).filter(User.email == email).first() if email else None
    # verify_password always spends the hashing time, so the response time does not reveal unknown emails.
    password_ok = verify_password(body.password, user.password_hash if user else None)
    if user is None or not password_ok:
        AUTH_EVENTS.labels(event="login_failed").inc()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Incorrect email or password.")
    AUTH_EVENTS.labels(event="login_ok").inc()
    guest = _calling_guest(db, authorization)
    if guest is not None:  # signing in from a guest session: their conversions move to this account
        guests.move_guest_data(db, guest, user)
        auth_sessions.revoke_all_sessions(db, guest.id, "guest_signed_in")
    return _start(db, user, request, response)


@router.post("/refresh", response_model=AuthResponse)
def refresh(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    mtk_refresh: str | None = Cookie(None),
) -> AuthResponse | JSONResponse:
    """New access token from the refresh cookie. The refresh token is rotated (single use)."""
    _throttle(f"refresh:{client_ip(request)}", 120, 60)
    if not mtk_refresh:
        raise HTTPException(status_code=401, detail="Please sign in to continue.")
    _require_csrf(request)
    try:
        issued = auth_sessions.rotate_refresh_token(db, mtk_refresh)
    except AuthError as exc:
        AUTH_EVENTS.labels(event=exc.code).inc()
        if exc.code == "refresh_reuse":
            logger.warning("Refresh token reuse detected; session revoked.")
        failed = JSONResponse(status_code=401, content=error_body(401, exc.message, reason=exc.code))
        failed.headers[REQUEST_ID_HEADER] = request_id_var.get()
        if exc.code != "refresh_race":  # a racing tab already stored the new cookie: do not wipe it
            _clear_session_cookies(failed)
        return failed
    AUTH_EVENTS.labels(event="refresh").inc()
    return _issue(response, issued)


@router.post("/logout", status_code=204)
def logout(
    request: Request,
    response: Response,
    authorization: str | None = Header(None),
    mtk_refresh: str | None = Cookie(None),
    db: Session = Depends(get_db),
) -> Response:
    """End this device's session (idempotent). Accepts the Bearer token and/or the refresh cookie."""
    bearer = authorization[7:].strip() if authorization and authorization.lower().startswith("bearer ") else ""
    if bearer:
        if auth_sessions.looks_like_jwt(bearer):
            sid = auth_sessions.session_id_of(bearer)
            session = db.get(AuthSession, sid) if sid else None
            if session is not None:
                auth_sessions.revoke_session(db, session, "logout")
        else:
            revoke_token(db, bearer)  # legacy opaque session token
    if mtk_refresh:
        if not bearer:
            _require_csrf(request)
        session = auth_sessions.session_for_refresh_token(db, mtk_refresh)
        if session is not None:
            auth_sessions.revoke_session(db, session, "logout")
    AUTH_EVENTS.labels(event="logout").inc()
    out = Response(status_code=204)
    _clear_session_cookies(out)
    return out


@router.post("/logout-all", status_code=204)
def logout_all(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> Response:
    """Sign out on every device (all sessions of the current user)."""
    auth_sessions.revoke_all_sessions(db, user.id, "logout_all")
    AUTH_EVENTS.labels(event="logout_all").inc()
    out = Response(status_code=204)
    _clear_session_cookies(out)
    return out


@router.post("/password/forgot", status_code=202, response_model=Message)
def forgot_password(
    body: ForgotPassword, request: Request, background: BackgroundTasks, db: Session = Depends(get_db)
) -> Message:
    """Email a single-use reset link. Always answers 202 with the same text, whether the account exists or not."""
    email = body.email.strip().lower()
    limit = settings.PASSWORD_RESET_RATE_LIMIT_PER_HOUR
    _throttle(f"reset-ip:{client_ip(request)}", limit * 3, 3600)
    _throttle(f"reset-email:{email}", limit, 3600)
    user = db.query(User).filter(User.email == email).first() if EMAIL_RE.match(email) else None
    if user is not None and user.email != DEV_USER_EMAIL:
        raw = auth_sessions.create_password_reset_token(db, user)
        background.add_task(mailer.send_password_reset, user.email, raw)  # after the response: constant timing
    AUTH_EVENTS.labels(event="password_reset_requested").inc()
    return Message(detail="If an account exists for that email, a reset link is on its way. It expires soon.")


@router.post("/password/reset", status_code=204)
def reset_password(body: ResetPassword, request: Request, db: Session = Depends(get_db)) -> Response:
    """Set a new password with a reset token. Signs the account out everywhere."""
    _throttle(f"reset-use:{client_ip(request)}", 20, 3600)
    problem = password_problem(body.password)
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    try:
        user = auth_sessions.consume_password_reset_token(db, body.token)
    except AuthError as exc:
        raise HTTPException(status_code=400, detail=exc.message) from None
    user.password_hash = hash_password(body.password)
    db.commit()
    auth_sessions.revoke_all_sessions(db, user.id, "password_reset")
    AUTH_EVENTS.labels(event="password_reset").inc()
    out = Response(status_code=204)
    _clear_session_cookies(out)
    return out


@router.post("/password/change", status_code=204)
def change_password(
    body: ChangePassword,
    request: Request,
    authorization: str | None = Header(None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Change the password (needs the current one). Other devices are signed out; this one stays signed in."""
    _throttle(f"pw-change:{user.id}", settings.LOGIN_RATE_LIMIT_PER_15_MIN, 900)
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Your current password is not correct.")
    problem = password_problem(body.new_password)
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    user.password_hash = hash_password(body.new_password)
    db.commit()
    bearer = authorization[7:].strip() if authorization and authorization.lower().startswith("bearer ") else ""
    current = auth_sessions.session_id_of(bearer) if bearer else None
    auth_sessions.revoke_all_sessions(db, user.id, "password_change", keep_session_id=current)
    AUTH_EVENTS.labels(event="password_change").inc()
    return Response(status_code=204)
