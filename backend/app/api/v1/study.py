"""Lecture to Notes API (/study, D61). Every lecture and doubt is private to its owner."""

from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.api.v1.auth import _throttle, client_ip
from app.core.config import settings
from app.core.database import get_db
from app.models.entities import Job, Lecture, LectureDoubt, User
from app.services import guests
from app.services.lectures import service, usage
from app.services.lectures.ai import ai_enabled
from app.services.lectures.errors import LectureError

router = APIRouter(prefix="/api/v1/study", tags=["Lecture to Notes"])


class LectureCreate(BaseModel):
    url: str | None = Field(None, max_length=500)
    asset_id: str | None = Field(None, max_length=36)
    language: str = Field("hinglish", max_length=16)
    subject: str | None = Field(None, max_length=120)


class DoubtCreate(BaseModel):
    question: str = Field(..., max_length=1000)


def _account(user: User) -> User:
    if guests.is_guest(user):
        raise LectureError(
            "account_needed",
            "Lecture notes use Google's Gemini AI, so they need a free account. Sign up to start.",
            403,
        )
    return user


def _owned(db: Session, lecture_id: str, user: User) -> Lecture:
    lecture = db.get(Lecture, lecture_id)
    if lecture is None or lecture.user_id != user.id:
        raise LectureError("not_found", "Lecture not found.", 404)
    return lecture


@router.get("/status")
def study_status() -> dict[str, Any]:
    """Public: whether lecture notes are switched on, the limits, and the sample lecture (if one is set)."""
    return {
        "enabled": ai_enabled(),
        "max_minutes": settings.LECTURE_MAX_SECONDS // 60,
        "languages": list(service.LANGUAGE_IDS),
        "sample_id": settings.LECTURE_SAMPLE_ID or None,
    }


@router.get("/sample")
def sample(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Public: the ready-made sample lecture, readable without an account (no AI call, no quota)."""
    lecture = db.get(Lecture, settings.LECTURE_SAMPLE_ID) if settings.LECTURE_SAMPLE_ID else None
    if lecture is None or lecture.status != "succeeded" or lecture.source != "youtube":
        raise LectureError("not_found", "No sample lecture is set up yet.", 404)
    data = service.to_dict(db, lecture)
    data["sample"] = True
    return data


@router.get("/usage")
def my_usage(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict[str, Any]:
    return usage.summary(db, user.id)


@router.post("/lectures", status_code=201)
def create_lecture(
    body: LectureCreate, request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> dict[str, Any]:
    _account(user)
    _throttle(f"study:{user.id}", 20, 3600)
    _throttle(f"study-ip:{client_ip(request)}", 40, 3600)
    lecture = service.start(db, user, body.url, body.asset_id, body.language, body.subject)
    return service.to_dict(db, lecture)


@router.get("/lectures")
def list_lectures(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> list[dict[str, Any]]:
    rows = db.query(Lecture).filter(Lecture.user_id == user.id).order_by(Lecture.created_at.desc()).limit(100).all()
    return [service.to_dict(db, x, full=False) for x in rows]


@router.get("/lectures/{lecture_id}")
def get_lecture(
    lecture_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> dict[str, Any]:
    return service.to_dict(db, _owned(db, lecture_id, user))


@router.post("/lectures/{lecture_id}/retry")
def retry_lecture(
    lecture_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> dict[str, Any]:
    _account(user)
    return service.to_dict(db, service.retry(db, _owned(db, lecture_id, user)))


@router.delete("/lectures/{lecture_id}", status_code=204)
def delete_lecture(lecture_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> None:
    lecture = _owned(db, lecture_id, user)
    if lecture.status in ("queued", "running"):
        raise LectureError("busy", "Wait until the notes are finished (or stopped) before deleting.", 409)
    db.query(LectureDoubt).filter(LectureDoubt.lecture_id == lecture.id).delete()
    if lecture.job_id:
        job = db.get(Job, lecture.job_id)
        if job is not None:
            job.params_json = {}
    db.delete(lecture)
    db.commit()


@router.get("/lectures/{lecture_id}/doubts")
def list_doubts(
    lecture_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> list[dict[str, Any]]:
    lecture = _owned(db, lecture_id, user)
    rows = (
        db.query(LectureDoubt)
        .filter(LectureDoubt.lecture_id == lecture.id, LectureDoubt.user_id == user.id)
        .order_by(LectureDoubt.created_at.asc())
        .all()
    )
    return [service.doubt_dict(d) for d in rows]


@router.post("/lectures/{lecture_id}/doubts", status_code=201)
def ask_doubt(
    lecture_id: str, body: DoubtCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> dict[str, Any]:
    _account(user)
    _throttle(f"doubt:{user.id}", 10, 60)
    return service.doubt_dict(service.ask(db, user, _owned(db, lecture_id, user), body.question))
