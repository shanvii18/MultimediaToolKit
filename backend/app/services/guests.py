"""Guest conversions and anonymous visitor counts (D59).

A guest is a normal ``User`` row with role ``guest`` and no email or password of its own (a reserved
``.invalid`` placeholder address). Guests sign in with the same JWT + refresh-cookie sessions as everyone else,
so every existing ownership check (``owned_by`` / ``is_owner``) already keeps one guest's files and jobs away
from every other user. On top of that, guests get a small, server-enforced allowance:

* ``GUEST_MAX_CONVERSIONS`` conversions in total, and ``GUEST_IP_DAILY_LIMIT`` per IP per rolling 24 h;
* fast on-server modes only (no hosted-AI modes) and no video tools;
* files up to ``GUEST_MAX_UPLOAD_BYTES`` and audio up to ``GUEST_MAX_MEDIA_SECONDS``.

Guest files are deleted after ``GUEST_RETENTION_HOURS`` (job rows keep only status and times); the account row
stays (it holds no personal data) so the 3-conversion limit holds and visitor and user counts never drop. Signing up while a guest turns the same row into a full account;
signing in to an existing account moves the guest's jobs and files over to it.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import os
import re
import uuid
from datetime import datetime, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.config import settings
from app.engines.base import ConversionSpec
from app.engines.registry import mode_kind
from app.models.entities import Asset, Job, JobLease, JobOutput, User, Visitor

logger = logging.getLogger(__name__)

GUEST_ROLE = "guest"
GUEST_EMAIL_DOMAIN = "guest.invalid"  # RFC 2606: can never be a real mailbox
VIDEO_EXTENSIONS = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".flv", ".wmv", ".m4v"}
AUDIO_EXTENSIONS = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac", ".opus", ".wma"}
BOT_RE = re.compile(
    r"bot|crawl|spider|slurp|preview|facebookexternalhit|embedly|headless|lighthouse|curl|wget|python-|"
    r"httpclient|go-http|axios|node-fetch|monitor|uptime|pingdom",
    re.IGNORECASE,
)


class GuestPolicyError(Exception):
    """A guest asked for something only accounts can do. ``reason`` is a stable code for the frontend."""

    def __init__(self, reason: str, message: str, status_code: int = 403) -> None:
        super().__init__(message)
        self.reason = reason
        self.message = message
        self.status_code = status_code


def is_guest(user: User | None) -> bool:
    return user is not None and user.role == GUEST_ROLE


def ip_hash(ip: str) -> str:
    """Keyed SHA-256 of an IP: lets us count per IP without ever storing the address."""
    return hmac.new(settings.SIGNING_SECRET.encode(), ip.encode(), hashlib.sha256).hexdigest()


def valid_visitor_id(raw: str | None) -> str | None:
    try:
        return str(uuid.UUID(str(raw))) if raw else None
    except ValueError:
        return None


def is_bot(user_agent: str | None) -> bool:
    return not user_agent or bool(BOT_RE.search(user_agent))


# ---------------- accounts ----------------
def create_guest(db: Session, visitor_id: str | None) -> User:
    guest_id = str(uuid.uuid4())
    guest = User(id=guest_id, email=f"guest-{guest_id}@{GUEST_EMAIL_DOMAIN}", role=GUEST_ROLE, password_hash=None)
    db.add(guest)
    db.flush()
    vid = valid_visitor_id(visitor_id)
    if vid:
        visitor = db.get(Visitor, vid)
        if visitor is not None:
            visitor.user_id = guest.id
    db.commit()
    db.refresh(guest)
    return guest


def move_guest_data(db: Session, guest: User, user: User) -> int:
    """Signing in to an existing account from a guest session: hand the guest's jobs and files to it."""
    if not is_guest(guest) or guest.id == user.id:
        return 0
    moved = db.query(Job).filter(Job.user_id == guest.id).update({Job.user_id: user.id}, synchronize_session=False)
    db.query(Asset).filter(Asset.owner_id == guest.id).update({Asset.owner_id: user.id}, synchronize_session=False)
    db.query(Visitor).filter(Visitor.user_id == guest.id).update({Visitor.user_id: user.id}, synchronize_session=False)
    db.commit()
    return int(moved)


def usage(db: Session, user: User) -> dict[str, int]:
    used = db.query(func.count(Job.id)).filter(Job.user_id == user.id).scalar() or 0
    return {"used": int(used), "limit": settings.GUEST_MAX_CONVERSIONS}


# ---------------- limits ----------------
def check_upload(user: User, filename: str, size: int | None) -> None:
    """Before storing a guest upload: no video files, and the guest size limit."""
    if not is_guest(user):
        return
    if os.path.splitext(filename or "")[1].lower() in VIDEO_EXTENSIONS:
        raise GuestPolicyError("guest_video", "Video tools need a free account. Sign up to use them.")
    if size is not None and size > settings.GUEST_MAX_UPLOAD_BYTES:
        mb = settings.GUEST_MAX_UPLOAD_BYTES // (1024 * 1024)
        raise GuestPolicyError(
            "guest_file_too_large", f"Without an account, files can be up to {mb} MB. Sign up for larger files.", 413
        )


def check_job(db: Session, user: User, spec: ConversionSpec, mode_id: str | None, inputs: list[Asset], ip: str) -> str:
    """Raise GuestPolicyError when a guest may not run this job; returns the IP hash to store on it."""
    if "video" in (spec.source, spec.target):
        raise GuestPolicyError("guest_video", "Video tools need a free account. Sign up to use them.")
    mode = spec.get_mode(mode_id)
    if mode_kind(mode) == "ai_provider":
        raise GuestPolicyError("guest_ai", "AI modes need a free account. Sign up, or pick a Fast mode.")
    if usage(db, user)["used"] >= settings.GUEST_MAX_CONVERSIONS:
        raise GuestPolicyError(
            "guest_limit",
            f"You have used your {settings.GUEST_MAX_CONVERSIONS} free conversions. Sign up free to keep going.",
        )
    hashed = ip_hash(ip)
    since = utcnow() - timedelta(hours=24)
    from_ip = db.query(func.count(Job.id)).filter(Job.client_ip_hash == hashed, Job.created_at >= since).scalar() or 0
    if from_ip >= settings.GUEST_IP_DAILY_LIMIT:
        raise GuestPolicyError(
            "guest_limit", "Free conversions from this network are used up for today. Sign up free to keep going."
        )
    for asset in inputs:
        if asset.size and asset.size > settings.GUEST_MAX_UPLOAD_BYTES:
            raise GuestPolicyError("guest_file_too_large", "This file is too large to use without an account.", 413)
        if os.path.splitext(asset.storage_key or asset.filename)[1].lower() in AUDIO_EXTENSIONS:
            _check_duration(asset)
    return hashed


def _check_duration(asset: Asset) -> None:
    from app.adapters.ffmpeg_adapter import ffmpeg_adapter
    from app.services.storage_service import storage_service

    path = storage_service.backend.local_path(asset.storage_key)
    if not path:
        return  # remote storage: the size limit still bounds the work
    try:
        duration = ffmpeg_adapter.probe(path).duration
    except Exception:  # noqa: BLE001 - an unreadable file fails later with a clear conversion error
        return
    if duration is not None and duration > settings.GUEST_MAX_MEDIA_SECONDS + 0.5:
        raise GuestPolicyError(
            "guest_media_too_long",
            f"Without an account, audio can be up to {settings.GUEST_MAX_MEDIA_SECONDS} seconds. "
            "Sign up for longer files.",
        )


# ---------------- clean-up ----------------
def purge_expired(db: Session, now: datetime | None = None) -> int:
    """Delete guest files older than the retention window and wipe the text typed into old guest jobs.

    The job rows themselves stay (status and timestamps only): they are what makes "3 conversions in total"
    hold after the clean-up, and what keeps the "people who converted" count from dropping.
    Returns the number of files deleted.
    """
    from app.services.storage_service import storage_service

    cutoff = (now or utcnow()) - timedelta(hours=settings.GUEST_RETENTION_HOURS)
    guest_ids = [uid for (uid,) in db.query(User.id).filter(User.role == GUEST_ROLE).all()]
    if not guest_ids:
        return 0
    old_jobs = (
        db.query(Job)
        .filter(Job.user_id.in_(guest_ids), Job.created_at < cutoff, Job.status.notin_(("queued", "running")))
        .all()
    )
    job_ids = [j.id for j in old_jobs]
    if job_ids:
        db.query(JobOutput).filter(JobOutput.job_id.in_(job_ids)).delete(synchronize_session=False)
        db.query(JobLease).filter(JobLease.job_id.in_(job_ids)).delete(synchronize_session=False)
        for job in old_jobs:
            if job.params_json or job.input_asset_ids:
                job.params_json = {}
                job.input_asset_ids = []
                job.cache_key = None
                job.progress_message = "Files deleted after 24 hours (guest)"
    db.flush()
    assets = db.query(Asset).filter(Asset.owner_id.in_(guest_ids), Asset.created_at < cutoff).all()
    deleted = 0
    for asset in assets:
        if db.query(JobOutput.id).filter(JobOutput.asset_id == asset.id).first():
            continue  # still an output of a job that is not old enough yet
        try:
            storage_service.delete(asset.storage_key)
        except Exception:  # noqa: BLE001 - a missing file must not block the clean-up
            logger.warning("Could not delete guest file %s", asset.storage_key)
        db.delete(asset)
        deleted += 1
    db.commit()
    if deleted:
        logger.info("Guest clean-up: %d files removed.", deleted)
    return deleted


# ---------------- visitors ----------------
def record_visit(db: Session, visitor_id: str | None, ip: str, user_agent: str | None, user: User | None) -> bool:
    """Count one visit of an anonymous browser id. Bots and malformed ids are ignored. True when counted."""
    vid = valid_visitor_id(visitor_id)
    if vid is None or is_bot(user_agent):
        return False
    now = utcnow()
    visitor = db.get(Visitor, vid)
    if visitor is None:
        visitor = Visitor(id=vid, first_seen=now, last_seen=now, visits=1, ip_hash=ip_hash(ip))
        db.add(visitor)
    else:
        visitor.visits = (visitor.visits or 0) + 1
        visitor.last_seen = now
    if user is not None:
        visitor.user_id = user.id
    db.commit()
    return True


def visitor_stats(db: Session) -> dict[str, int]:
    now = utcnow()
    total = db.query(func.count(Visitor.id)).scalar() or 0
    last_30 = db.query(func.count(Visitor.id)).filter(Visitor.last_seen >= now - timedelta(days=30)).scalar() or 0
    today = db.query(func.count(Visitor.id)).filter(Visitor.last_seen >= now - timedelta(hours=24)).scalar() or 0
    converters = db.query(func.count(func.distinct(Job.user_id))).filter(Job.user_id.isnot(None)).scalar() or 0
    guests = db.query(func.count(User.id)).filter(User.role == GUEST_ROLE).scalar() or 0
    return {
        "visitors_total": int(total),
        "visitors_30d": int(last_30),
        "visitors_24h": int(today),
        "people_who_converted": int(converters),
        "guest_accounts": int(guests),
    }
