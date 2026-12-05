"""
Sign-in sessions: short-lived JWT access tokens + rotating one-time refresh tokens.

* **Access token**: HS256 JWT, ``ACCESS_TOKEN_TTL_SECONDS`` (15 min). Claims: ``sub`` (user id), ``sid``
  (session id), ``role``, ``iat``, ``exp``, ``iss``, ``typ``. The browser keeps it in memory only and sends it
  as ``Authorization: Bearer``. The API verifies the signature and expiry, then loads the user and checks
  that the session is still active (one indexed lookup), so sign-out and password changes take effect at
  once instead of after the token expires. Roles are always read from the database, never trusted from
  the token.
* **Refresh token**: 256-bit random string in an httpOnly cookie, stored only as SHA-256. Every refresh
  marks it used and issues a new one (rotation). Presenting an already-used token again means it was
  copied: the whole session is revoked (reuse detection), except within a few seconds of its rotation,
  which is two tabs refreshing at once.
* **Password reset token**: 256-bit random, single use, ``PASSWORD_RESET_TTL_MINUTES``, SHA-256 stored.
"""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import jwt
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.config import settings
from app.models.entities import AccessKey, AuthSession, PasswordResetToken, RefreshToken, User

ISSUER = "multimediatoolkit"
ALGORITHM = "HS256"
ACCESS_TYPE = "access"
SESSION_LABEL = "session"  # label of the pre-JWT opaque session tokens in access_keys


class AuthError(Exception):
    """Refresh/reset rejected. ``code`` is machine-readable; ``message`` is safe to show."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class IssuedTokens:
    access_token: str
    access_expires_at: datetime
    refresh_token: str
    session: AuthSession
    user: User


def _sha256(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def looks_like_jwt(token: str) -> bool:
    return token.count(".") == 2 and not token.startswith("mtk_")


# ---------------- access tokens (JWT) ----------------
def create_access_token(user: User, session_id: str, ttl_seconds: int | None = None) -> tuple[str, datetime]:
    now = utcnow()
    expires = now + timedelta(seconds=settings.ACCESS_TOKEN_TTL_SECONDS if ttl_seconds is None else ttl_seconds)
    claims = {
        "iss": ISSUER,
        "typ": ACCESS_TYPE,
        "sub": user.id,
        "sid": session_id,
        "role": user.role,
        "iat": int(_epoch(now)),
        "exp": int(_epoch(expires)),
    }
    return jwt.encode(claims, settings.jwt_secret, algorithm=ALGORITHM), expires


def _epoch(naive_utc: datetime) -> float:
    return (naive_utc - datetime(1970, 1, 1)).total_seconds()


def decode_access_token(token: str) -> dict[str, Any] | None:
    """Claims of a valid, unexpired access token, else None. Only HS256 is accepted (no ``alg`` confusion)."""
    try:
        claims: dict[str, Any] = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[ALGORITHM],
            issuer=ISSUER,
            options={"require": ["exp", "iat", "sub", "sid", "iss"]},
        )
    except jwt.PyJWTError:
        return None
    return claims if claims.get("typ") == ACCESS_TYPE else None


def user_for_access_token(db: Session, token: str) -> User | None:
    """User of a valid access token whose session is still active."""
    claims = decode_access_token(token)
    if claims is None:
        return None
    row = (
        db.query(User, AuthSession)
        .join(AuthSession, AuthSession.user_id == User.id)
        .filter(AuthSession.id == claims["sid"], User.id == claims["sub"])
        .first()
    )
    if row is None:
        return None
    user, session = row
    if session.revoked_at is not None or session.expires_at <= utcnow():
        return None
    return user


# ---------------- sessions + refresh tokens ----------------
def _new_refresh(db: Session, session: AuthSession) -> str:
    raw = secrets.token_urlsafe(32)
    db.add(RefreshToken(session_id=session.id, token_hash=_sha256(raw), expires_at=session.expires_at))
    return raw


def start_session(db: Session, user: User, user_agent: str | None = None, ip: str | None = None) -> IssuedTokens:
    """Sign ``user`` in on a new device: new session, first refresh token, first access token."""
    session = AuthSession(
        user_id=user.id,
        expires_at=utcnow() + timedelta(days=settings.REFRESH_TOKEN_TTL_DAYS),
        user_agent=(user_agent or "")[:255] or None,
        ip=(ip or "")[:64] or None,
    )
    db.add(session)
    db.flush()
    refresh = _new_refresh(db, session)
    db.commit()
    access, access_exp = create_access_token(user, session.id)
    return IssuedTokens(access, access_exp, refresh, session, user)


def rotate_refresh_token(db: Session, raw: str) -> IssuedTokens:
    """Exchange a refresh token for a new access token and a new refresh token (the old one is spent)."""
    now = utcnow()
    token = db.query(RefreshToken).filter(RefreshToken.token_hash == _sha256(raw or "")).first()
    if token is None:
        raise AuthError("invalid_refresh", "Your session has expired. Please sign in again.")
    session = db.get(AuthSession, token.session_id)
    if session is None or session.revoked_at is not None or session.expires_at <= now or token.expires_at <= now:
        raise AuthError("invalid_refresh", "Your session has expired. Please sign in again.")

    # Spend the token atomically: of two concurrent requests with the same token only one wins.
    spent = db.execute(
        update(RefreshToken)
        .where(RefreshToken.id == token.id, RefreshToken.used_at.is_(None))
        .values(used_at=now)
        .execution_options(synchronize_session=False)
    )
    if spent.rowcount != 1:  # type: ignore[attr-defined]
        db.rollback()
        db.refresh(token)
        used_at = token.used_at or now
        if (now - used_at).total_seconds() <= settings.REFRESH_REUSE_GRACE_SECONDS:
            raise AuthError("refresh_race", "This session was just refreshed in another tab. Please retry.")
        revoke_session(db, session, "refresh_reuse")
        raise AuthError("refresh_reuse", "This sign-in link was used twice, so the session was ended. Sign in again.")

    session.last_used_at = now
    refresh = _new_refresh(db, session)
    user = db.get(User, session.user_id)
    db.commit()
    if user is None:
        raise AuthError("invalid_refresh", "Your session has expired. Please sign in again.")
    access, access_exp = create_access_token(user, session.id)
    return IssuedTokens(access, access_exp, refresh, session, user)


def session_for_refresh_token(db: Session, raw: str) -> AuthSession | None:
    token = db.query(RefreshToken).filter(RefreshToken.token_hash == _sha256(raw or "")).first()
    return db.get(AuthSession, token.session_id) if token else None


def revoke_session(db: Session, session: AuthSession, reason: str) -> None:
    if session.revoked_at is None:
        session.revoked_at = utcnow()
        session.revoke_reason = reason
    db.commit()


def revoke_all_sessions(db: Session, user_id: str, reason: str, keep_session_id: str | None = None) -> int:
    """Sign the user out everywhere (optionally except the current device). Also ends legacy opaque
    session tokens; CLI-issued access keys are left alone (they are revoked with ``app.cli revoke``)."""
    now = utcnow()
    query = db.query(AuthSession).filter(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
    if keep_session_id:
        query = query.filter(AuthSession.id != keep_session_id)
    sessions = query.all()
    for s in sessions:
        s.revoked_at, s.revoke_reason = now, reason
    for key in (
        db.query(AccessKey)
        .filter(AccessKey.user_id == user_id, AccessKey.label == SESSION_LABEL, AccessKey.revoked_at.is_(None))
        .all()
    ):
        key.revoked_at = now
    db.commit()
    return len(sessions)


def session_id_of(token: str) -> str | None:
    claims = decode_access_token(token)
    return str(claims["sid"]) if claims else None


# ---------------- password reset ----------------
def create_password_reset_token(db: Session, user: User) -> str:
    """New single-use reset token; earlier unused ones for this user stop working."""
    now = utcnow()
    for old in (
        db.query(PasswordResetToken)
        .filter(PasswordResetToken.user_id == user.id, PasswordResetToken.used_at.is_(None))
        .all()
    ):
        old.used_at = now
    raw = secrets.token_urlsafe(32)
    db.add(
        PasswordResetToken(
            user_id=user.id,
            token_hash=_sha256(raw),
            expires_at=now + timedelta(minutes=settings.PASSWORD_RESET_TTL_MINUTES),
        )
    )
    db.commit()
    return raw


def consume_password_reset_token(db: Session, raw: str) -> User:
    """Spend a reset token and return its user; raises AuthError when it is unknown, used or expired."""
    now = utcnow()
    token = db.query(PasswordResetToken).filter(PasswordResetToken.token_hash == _sha256(raw or "")).first()
    if token is None or token.expires_at <= now:
        raise AuthError("invalid_reset_token", "This reset link is invalid or has expired. Please request a new one.")
    spent = db.execute(
        update(PasswordResetToken)
        .where(PasswordResetToken.id == token.id, PasswordResetToken.used_at.is_(None))
        .values(used_at=now)
        .execution_options(synchronize_session=False)
    )
    if spent.rowcount != 1:  # type: ignore[attr-defined]
        db.rollback()
        raise AuthError("invalid_reset_token", "This reset link was already used. Please request a new one.")
    user = db.get(User, token.user_id)
    if user is None:
        db.rollback()
        raise AuthError("invalid_reset_token", "This reset link is invalid or has expired. Please request a new one.")
    return user
