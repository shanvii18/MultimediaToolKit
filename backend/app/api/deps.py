"""Request dependencies: current user resolution and ownership scoping."""

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy import ColumnElement, or_
from sqlalchemy.orm import InstrumentedAttribute, Session

from app.core.config import AUTH_MODE_DEV_OPEN, settings
from app.core.database import get_db
from app.core.security import authenticate_access_key, get_or_create_dev_user, is_dev_user
from app.models.entities import User
from app.services.auth_sessions import looks_like_jwt, user_for_access_token

ADMIN_ROLE = "admin"


def _extract_key(authorization: str | None, x_access_key: str | None) -> str | None:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip() or None
    if x_access_key:
        return x_access_key.strip() or None
    return None


def resolve_user(db: Session, authorization: str | None, x_access_key: str | None) -> User | None:
    """
    Returns the authenticated user, the local developer user (dev_open mode, no key sent),
    or None. Raises 401 when a key is sent but invalid/revoked.
    """
    raw_key = _extract_key(authorization, x_access_key)
    if raw_key:
        # JWT access token (browser sign-in) or opaque access key (CLI invite / pre-JWT session token).
        user = user_for_access_token(db, raw_key) if looks_like_jwt(raw_key) else authenticate_access_key(db, raw_key)
        if not user:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, detail="Your session has expired. Please sign in again."
            )
        return user
    if settings.effective_auth_mode == AUTH_MODE_DEV_OPEN:
        return get_or_create_dev_user(db)
    return None


def get_current_user(
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
    x_access_key: str | None = Header(None),
) -> User:
    user = resolve_user(db, authorization, x_access_key)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Please sign in to continue.",
        )
    return user


def get_optional_user(
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
    x_access_key: str | None = Header(None),
) -> User | None:
    return resolve_user(db, authorization, x_access_key)


def require_admin(user: User = Depends(get_current_user)) -> User:
    """Only accounts with role "admin" (set with ``python -m app.cli set-role``)."""
    if user.role != ADMIN_ROLE:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="This action needs an administrator account.")
    return user


def owned_by(column: InstrumentedAttribute[str | None], user: User) -> ColumnElement[bool]:
    """
    SQL filter restricting rows to the user. The local developer user (development only)
    additionally sees legacy rows created before ownership existed (owner NULL).
    """
    if is_dev_user(user):
        return or_(column == user.id, column.is_(None))
    return column == user.id


def is_owner(owner_id: str | None, user: User | None) -> bool:
    if user is None:
        return False
    if owner_id == user.id:
        return True
    return owner_id is None and is_dev_user(user)
