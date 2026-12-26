"""Administrator endpoints (role "admin" only): list users, change roles, force sign-out, usage stats.

The first admin is made on the server with ``python -m app.cli set-role --email you@example.com --role admin``;
after that, admins can promote others here. An admin cannot demote themselves, so the last admin
cannot lock everyone out by accident.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.core.clock import utcnow
from app.core.database import get_db
from app.core.security import DEV_USER_EMAIL
from app.models.entities import AuthSession, Job, User
from app.services import guests
from app.services.auth_sessions import revoke_all_sessions
from app.services.guests import GUEST_ROLE

router = APIRouter(prefix="/api/v1/admin", tags=["Admin"], dependencies=[Depends(require_admin)])


class AdminUser(BaseModel):
    id: str
    email: str
    role: str
    created_at: datetime
    has_password: bool
    active_sessions: int
    jobs: int


class RoleChange(BaseModel):
    role: Literal["user", "admin"]


class Stats(BaseModel):
    users: int
    admins: int
    active_sessions: int
    jobs_by_status: dict[str, int]
    # Visitor counts (D59): unique browsers, not verified people.
    visitors_total: int = 0
    visitors_30d: int = 0
    visitors_24h: int = 0
    people_who_converted: int = 0
    guest_accounts: int = 0


def _active_sessions_by_user(db: Session) -> dict[str, int]:
    rows = (
        db.query(AuthSession.user_id, func.count(AuthSession.id))
        .filter(AuthSession.revoked_at.is_(None), AuthSession.expires_at > utcnow())
        .group_by(AuthSession.user_id)
        .all()
    )
    return {uid: n for uid, n in rows}


@router.get("/users", response_model=list[AdminUser])
def list_users(
    limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), db: Session = Depends(get_db)
) -> list[AdminUser]:
    """Accounts, newest first (the local development user and guest accounts are hidden; see /stats)."""
    users = (
        db.query(User)
        .filter(User.email != DEV_USER_EMAIL, User.role != GUEST_ROLE)
        .order_by(User.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    ids = [u.id for u in users]
    sessions = _active_sessions_by_user(db)
    jobs = dict(db.query(Job.user_id, func.count(Job.id)).filter(Job.user_id.in_(ids)).group_by(Job.user_id).all())
    return [
        AdminUser(
            id=u.id,
            email=u.email,
            role=u.role,
            created_at=u.created_at,
            has_password=bool(u.password_hash),
            active_sessions=sessions.get(u.id, 0),
            jobs=jobs.get(u.id, 0),
        )
        for u in users
    ]


def _target(db: Session, user_id: str) -> User:
    user = db.get(User, user_id)
    if user is None or user.email == DEV_USER_EMAIL:
        raise HTTPException(status_code=404, detail="User not found")
    return user


@router.patch("/users/{user_id}", response_model=AdminUser)
def change_role(
    user_id: str, body: RoleChange, db: Session = Depends(get_db), admin: User = Depends(require_admin)
) -> AdminUser:
    """Make a user an admin or a normal user. Roles are read from the database on every request, so the
    change applies to their next request without signing them out."""
    user = _target(db, user_id)
    if user.id == admin.id and body.role != "admin":
        raise HTTPException(status_code=409, detail="You cannot remove your own admin role.")
    user.role = body.role
    db.commit()
    return list_users_one(db, user)


def list_users_one(db: Session, user: User) -> AdminUser:
    return AdminUser(
        id=user.id,
        email=user.email,
        role=user.role,
        created_at=user.created_at,
        has_password=bool(user.password_hash),
        active_sessions=_active_sessions_by_user(db).get(user.id, 0),
        jobs=db.query(func.count(Job.id)).filter(Job.user_id == user.id).scalar() or 0,
    )


@router.post("/users/{user_id}/sign-out", status_code=204)
def force_sign_out(user_id: str, db: Session = Depends(get_db)) -> None:
    """End every session of a user (e.g. a lost laptop). Their next request needs a new sign-in."""
    revoke_all_sessions(db, _target(db, user_id).id, "admin_sign_out")


@router.get("/stats", response_model=Stats)
def stats(db: Session = Depends(get_db)) -> Stats:
    """Account and job counts for the admin overview."""
    users = db.query(func.count(User.id)).filter(User.email != DEV_USER_EMAIL, User.role != GUEST_ROLE).scalar() or 0
    admins = db.query(func.count(User.id)).filter(User.role == "admin").scalar() or 0
    by_status = dict(db.query(Job.status, func.count(Job.id)).group_by(Job.status).all())
    active = sum(_active_sessions_by_user(db).values())
    return Stats(
        users=users, admins=admins, active_sessions=active, jobs_by_status=by_status, **guests.visitor_stats(db)
    )
