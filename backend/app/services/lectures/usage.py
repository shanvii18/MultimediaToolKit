"""Daily AI usage for the Gemini free tier (8 h of YouTube video a day for the whole key).

Days follow Pacific time, because Google resets the free quota at midnight Pacific. Usage is stored per
user and for the whole project (user_id ""), so one busy user can't use up everyone's allowance.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.config import settings
from app.models.entities import AiUsage
from app.services.lectures import errors
from app.services.lectures.errors import LectureError

PROJECT = ""
VIDEO = "youtube_seconds"
DOUBTS = "doubts"
REQUESTS = "requests"


def _pacific_offset(now_utc: datetime) -> timedelta:
    """UTC-7 during US daylight time (2nd Sunday of March to 1st Sunday of November), else UTC-8."""
    year = now_utc.year

    def nth_sunday(month: int, n: int) -> datetime:
        first = datetime(year, month, 1)
        return first + timedelta(days=(6 - first.weekday()) % 7 + 7 * (n - 1))

    dst_start = nth_sunday(3, 2) + timedelta(hours=10)  # 02:00 PST = 10:00 UTC
    dst_end = nth_sunday(11, 1) + timedelta(hours=9)  # 02:00 PDT = 09:00 UTC
    naive = now_utc.replace(tzinfo=None)
    return timedelta(hours=-7) if dst_start <= naive < dst_end else timedelta(hours=-8)


def today(now: datetime | None = None) -> str:
    now = now or utcnow()
    return (now.replace(tzinfo=None) + _pacific_offset(now)).strftime("%Y-%m-%d")


def reset_time_ist(now: datetime | None = None) -> str:
    """When the daily allowance resets, in India time (13:30 in winter, 12:30 in US summer)."""
    now = now or utcnow()
    hours = -_pacific_offset(now).total_seconds() / 3600
    ist = timezone(timedelta(hours=5, minutes=30))
    reset_utc = datetime(2000, 1, 1, int(hours), 0, tzinfo=UTC)
    return reset_utc.astimezone(ist).strftime("%H:%M")


def used(db: Session, user_id: str, kind: str, day: str | None = None) -> int:
    row = db.query(AiUsage).filter_by(day=day or today(), user_id=user_id, kind=kind).first()
    return row.amount if row else 0


def add(db: Session, user_id: str, kind: str, amount: int) -> None:
    """Add to today's counters for the user and the whole project (commits)."""
    day = today()
    for uid in {user_id, PROJECT}:
        for _ in range(2):
            row = db.query(AiUsage).filter_by(day=day, user_id=uid, kind=kind).first()
            if row is None:
                db.add(AiUsage(day=day, user_id=uid, kind=kind, amount=amount))
            else:
                row.amount += amount
            try:
                db.commit()
                break
            except IntegrityError:  # another worker created the row first: add to it instead
                db.rollback()


def check_video(db: Session, user_id: str, seconds: int) -> None:
    """Raise before reading ``seconds`` of new video if the user's or the project's allowance can't cover it."""
    project_left = settings.LECTURE_PROJECT_DAILY_SECONDS - used(db, PROJECT, VIDEO)
    if project_left < seconds:
        raise LectureError("quota_project", errors.PROJECT_QUOTA.replace("13:30", reset_time_ist()), 429)
    user_left = settings.LECTURE_USER_DAILY_SECONDS - used(db, user_id, VIDEO)
    if user_left < seconds:
        raise LectureError("quota_user", errors.user_quota(max(0, user_left) // 60), 429)


def check_doubt(db: Session, user_id: str) -> None:
    if used(db, user_id, DOUBTS) >= settings.LECTURE_DOUBTS_PER_DAY:
        raise LectureError(
            "quota_doubts",
            f"You've asked {settings.LECTURE_DOUBTS_PER_DAY} doubts today, the daily limit. Ask more tomorrow.",
            429,
        )


def summary(db: Session, user_id: str) -> dict[str, int | str]:
    return {
        "video_minutes_used": used(db, user_id, VIDEO) // 60,
        "video_minutes_limit": settings.LECTURE_USER_DAILY_SECONDS // 60,
        "site_minutes_left": max(0, settings.LECTURE_PROJECT_DAILY_SECONDS - used(db, PROJECT, VIDEO)) // 60,
        "doubts_used": used(db, user_id, DOUBTS),
        "doubts_limit": settings.LECTURE_DOUBTS_PER_DAY,
        "resets_at_ist": reset_time_ist(),
    }
