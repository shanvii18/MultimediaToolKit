"""ORM models (SQLAlchemy 2.0 typed style).

``Mapped[...]`` annotations give mypy real Python types for every column (``Mapped[str]`` is a
``str`` on an instance), so the type checker catches mistakes such as comparing a column object
with a string. The schema itself is owned by Alembic (``migrations/versions``); these classes
must match it exactly.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.clock import utcnow
from app.core.database import Base


def generate_uuid() -> str:
    """Primary keys are random UUID4 strings: unguessable and safe to show in URLs."""
    return str(uuid.uuid4())


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    role: Mapped[str] = mapped_column(String(50), default="user")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    projects: Mapped[list[Project]] = relationship(back_populates="owner", cascade="all, delete-orphan")


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    owner_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(255))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    owner: Mapped[User | None] = relationship(back_populates="projects")
    assets: Mapped[list[Asset]] = relationship(back_populates="project", cascade="all, delete-orphan")
    jobs: Mapped[list[Job]] = relationship(back_populates="project", cascade="all, delete-orphan")


class Asset(Base):
    __tablename__ = "assets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    project_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("projects.id"), nullable=True, index=True)
    owner_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True, index=True)
    filename: Mapped[str] = mapped_column(String(255))
    storage_key: Mapped[str] = mapped_column(String(512))
    media_type: Mapped[str] = mapped_column(String(100))
    size: Mapped[int] = mapped_column(Integer, default=0)
    checksum: Mapped[str | None] = mapped_column(String(64), nullable=True)
    metadata_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=dict, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    project: Mapped[Project | None] = relationship(back_populates="assets")
    outputs: Mapped[list[JobOutput]] = relationship(back_populates="asset", cascade="all, delete-orphan")


class Job(Base):
    __tablename__ = "jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    project_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("projects.id"), nullable=True, index=True)
    user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True, index=True)
    # Conversion id from the registry, e.g. "video_to_audio" or "text_to_image".
    tool: Mapped[str] = mapped_column(String(100), index=True)
    # queued -> running -> succeeded | failed | cancelled
    status: Mapped[str] = mapped_column(String(50), default="queued", index=True)
    progress: Mapped[int] = mapped_column(Integer, default=0)
    progress_message: Mapped[str | None] = mapped_column(String(255), nullable=True)  # current step (0002)
    input_asset_ids: Mapped[list[str] | None] = mapped_column(JSON, default=list, nullable=True)
    params_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=dict, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # Client-supplied key (Idempotency-Key header): a retried submission returns the same job (0004).
    idempotency_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Result cache (0005): key of this request; on a cache hit, the job whose outputs were reused.
    cache_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    cached_from: Mapped[str | None] = mapped_column(String(36), nullable=True)
    # Keyed hash of the client IP for guest jobs only (per-IP guest limit, 0007); never the raw IP.
    client_ip_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)

    __table_args__ = (Index("uq_jobs_user_idempotency", "user_id", "idempotency_key", unique=True),)

    project: Mapped[Project | None] = relationship(back_populates="jobs")
    outputs: Mapped[list[JobOutput]] = relationship(back_populates="job", cascade="all, delete-orphan")


class JobOutput(Base):
    __tablename__ = "job_outputs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    job_id: Mapped[str] = mapped_column(String(36), ForeignKey("jobs.id"), index=True)
    asset_id: Mapped[str] = mapped_column(String(36), ForeignKey("assets.id"), index=True)
    output_type: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    job: Mapped[Job] = relationship(back_populates="outputs")
    asset: Mapped[Asset] = relationship(back_populates="outputs")


class AccessKey(Base):
    """Bearer token: a sign-in session (label "session", expires) or a CLI-issued access key.

    Only a SHA-256 hash of the token is stored, so a database leak reveals no usable token.
    """

    __tablename__ = "access_keys"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), index=True)
    key_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    label: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)  # NULL = no expiry (CLI keys)

    user: Mapped[User] = relationship()


class AuthSession(Base):
    """One signed-in device (0006). Access JWTs carry its id (``sid``), so revoking it signs that device out
    at once; its refresh tokens form one rotation family."""

    __tablename__ = "auth_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime)  # absolute limit; rotation never extends it
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # logout | logout_all | password_reset | password_change | refresh_reuse | role_change
    revoke_reason: Mapped[str | None] = mapped_column(String(32), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(255), nullable=True)
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True)


class RefreshToken(Base):
    """One-time refresh token (only its SHA-256 is stored). ``used_at`` is set when it is rotated."""

    __tablename__ = "refresh_tokens"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    session_id: Mapped[str] = mapped_column(String(36), ForeignKey("auth_sessions.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    session: Mapped[AuthSession] = relationship()


class PasswordResetToken(Base):
    """Single-use, short-lived password reset token sent by email (only its SHA-256 is stored)."""

    __tablename__ = "password_reset_tokens"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class JobLease(Base):
    """Worker lease for a running job: who holds it and when it last sent a heartbeat.

    Kept in its own table so abandoned jobs can be detected and recovered (see services/job_queue.py).
    """

    __tablename__ = "job_leases"

    job_id: Mapped[str] = mapped_column(String(36), ForeignKey("jobs.id"), primary_key=True)
    worker_id: Mapped[str] = mapped_column(String(100))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    claimed_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    heartbeat_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class UsageEvent(Base):
    __tablename__ = "usage_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True, index=True)
    job_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("jobs.id"), nullable=True, index=True)
    event_type: Mapped[str] = mapped_column(String(100))
    units: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Visitor(Base):
    """One browser that opened the site (anonymous random id kept in the browser), for visitor counts (0007).

    No name, email or raw IP: only a keyed IP hash for de-duplication and, once known, the account it used.
    """

    __tablename__ = "visitors"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    first_seen: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    last_seen: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    visits: Mapped[int] = mapped_column(Integer, default=1)
    ip_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True, index=True)


class Lecture(Base):
    """One lecture turned into notes (/study, 0008). YouTube results are shared by cache_key; uploads never."""

    __tablename__ = "lectures"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), index=True)
    source: Mapped[str] = mapped_column(String(16))  # youtube | upload
    video_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    asset_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("assets.id"), nullable=True)
    title: Mapped[str | None] = mapped_column(String(300), nullable=True)
    duration_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    language: Mapped[str] = mapped_column(String(16))
    subject: Mapped[str | None] = mapped_column(String(120), nullable=True)
    prompt_version: Mapped[str] = mapped_column(String(16))
    cache_key: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    step: Mapped[str | None] = mapped_column(String(120), nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    job_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    notes: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)  # short, long, diagrams, questions
    video_seconds_used: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    sections: Mapped[list[LectureSection]] = relationship(
        back_populates="lecture", cascade="all, delete-orphan", order_by="LectureSection.idx"
    )


class LectureSection(Base):
    """One 15-minute part of a lecture. Saved as soon as it is read, so a retry continues from here."""

    __tablename__ = "lecture_sections"
    __table_args__ = (Index("ix_lecture_sections_lecture_idx", "lecture_id", "idx", unique=True),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    lecture_id: Mapped[str] = mapped_column(String(36), ForeignKey("lectures.id"), index=True)
    idx: Mapped[int] = mapped_column(Integer)
    start_seconds: Mapped[int] = mapped_column(Integer)
    end_seconds: Mapped[int] = mapped_column(Integer)
    transcript: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON, nullable=True)  # [{t, text}]
    notes: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    lecture: Mapped[Lecture] = relationship(back_populates="sections")


class LectureDoubt(Base):
    """A question asked about a lecture and the answer, with the timestamps it was based on."""

    __tablename__ = "lecture_doubts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    lecture_id: Mapped[str] = mapped_column(String(36), ForeignKey("lectures.id"), index=True)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), index=True)
    question: Mapped[str] = mapped_column(Text)
    answer: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class AiUsage(Base):
    """Daily AI usage per user ("" = the whole project), for the free-tier limits of Lecture to Notes."""

    __tablename__ = "ai_usage"
    __table_args__ = (Index("ix_ai_usage_day_user_kind", "day", "user_id", "kind", unique=True),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    day: Mapped[str] = mapped_column(String(10))  # YYYY-MM-DD in Pacific time (Gemini's daily reset)
    user_id: Mapped[str] = mapped_column(String(36))
    kind: Mapped[str] = mapped_column(String(32))  # youtube_seconds | requests | doubts
    amount: Mapped[int] = mapped_column(Integer, default=0)
