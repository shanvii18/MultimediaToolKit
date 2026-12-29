"""Start lectures (with the cache), answer doubts, and shape lectures for the API."""

from __future__ import annotations

import hashlib
from typing import Any

from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.config import settings
from app.models.entities import Asset, Job, Lecture, LectureDoubt, LectureSection, User
from app.services.lectures import clean, errors, prompts, retrieval, usage, youtube
from app.services.lectures.ai import ai_enabled, get_ai
from app.services.lectures.errors import LectureError

TOOL = "lecture_to_notes"
LANGUAGE_IDS = ("hinglish", "english", "hindi")


def cache_key(video_id: str, language: str) -> str:
    raw = f"{video_id}|{language}|{settings.LECTURE_PROMPT_VERSION}"
    return hashlib.sha256(raw.encode()).hexdigest()


def _queue(db: Session, lecture: Lecture, inputs: list[str]) -> None:
    job = Job(
        user_id=lecture.user_id,
        tool=TOOL,
        input_asset_ids=inputs,
        params_json={"lecture_id": lecture.id, "mode": "gemini"},
        status="queued",
        progress=0,
    )
    db.add(job)
    db.flush()
    lecture.job_id, lecture.status, lecture.step = job.id, "queued", "Waiting to start"


def _copy_cached(db: Session, source: Lecture, user: User, subject: str | None) -> Lecture:
    """Someone already made notes for this video in this language: copy them, no AI call, no quota."""
    copy = Lecture(
        user_id=user.id,
        source="youtube",
        video_id=source.video_id,
        title=source.title,
        duration_seconds=source.duration_seconds,
        language=source.language,
        subject=subject or source.subject,
        prompt_version=source.prompt_version,
        cache_key=source.cache_key,
        status="succeeded",
        step="Done (already made before, opened from the cache)",
        notes=source.notes,
        completed_at=utcnow(),
    )
    db.add(copy)
    db.flush()
    for s in source.sections:
        db.add(
            LectureSection(
                lecture_id=copy.id,
                idx=s.idx,
                start_seconds=s.start_seconds,
                end_seconds=s.end_seconds,
                transcript=s.transcript,
                notes=s.notes,
            )
        )
    db.commit()
    db.refresh(copy)
    return copy


def start(
    db: Session, user: User, url: str | None, asset_id: str | None, language: str, subject: str | None
) -> Lecture:
    if language not in LANGUAGE_IDS:
        raise LectureError("bad_language", "Choose English, Hindi or Hinglish.")
    subject = (subject or "").strip()[:120] or None
    if not ai_enabled():
        raise LectureError("ai_unavailable", errors.AI_OFF, 503)
    if bool(url) == bool(asset_id):
        raise LectureError("bad_input", "Paste one YouTube link, or upload one recording.")

    if url:
        video_id = youtube.parse_video_id(url)
        if not video_id:
            raise LectureError("invalid_link", errors.INVALID_LINK)
        key = cache_key(video_id, language)
        done = (
            db.query(Lecture)
            .filter(Lecture.cache_key == key, Lecture.status == "succeeded")
            .order_by(Lecture.completed_at.desc())
            .first()
        )
        if done is not None:
            return _copy_cached(db, done, user, subject)
        mine = (
            db.query(Lecture)
            .filter(Lecture.user_id == user.id, Lecture.cache_key == key, Lecture.status.in_(("queued", "running")))
            .first()
        )
        if mine is not None:
            return mine  # already being made: don't start (and pay for) a second copy
        info = youtube.check_video(video_id)
        usage.check_video(db, user.id, min(settings.LECTURE_SECTION_SECONDS, info.duration_seconds or 10**9))
        lecture = Lecture(
            user_id=user.id,
            source="youtube",
            video_id=video_id,
            title=info.title,
            duration_seconds=info.duration_seconds,
            language=language,
            subject=subject,
            prompt_version=settings.LECTURE_PROMPT_VERSION,
            cache_key=key,
        )
        db.add(lecture)
        db.flush()
        _queue(db, lecture, [])
        db.commit()
        return lecture

    asset = db.get(Asset, asset_id)
    if asset is None or asset.owner_id != user.id:
        raise LectureError("not_found", "That upload wasn't found.", 404)
    if not (asset.media_type or "").startswith(("audio/", "video/")):
        raise LectureError("bad_input", "Upload an audio or video recording of the lecture.")
    if (asset.size or 0) > settings.LECTURE_UPLOAD_MAX_BYTES:
        raise LectureError("upload_too_large", "This file is too large. Upload a recording up to 300 MB.")
    duration = _asset_duration(asset)
    if duration and duration > settings.LECTURE_MAX_SECONDS:
        raise LectureError("video_too_long", errors.too_long(round(duration / 60), settings.LECTURE_MAX_SECONDS // 60))
    lecture = Lecture(
        user_id=user.id,
        source="upload",
        asset_id=asset.id,
        title=(asset.filename or "Lecture").rsplit(".", 1)[0][:300],
        duration_seconds=duration,
        language=language,
        subject=subject,
        prompt_version=settings.LECTURE_PROMPT_VERSION,
        cache_key=None,  # uploads are private: never shared through the cache
    )
    db.add(lecture)
    db.flush()
    _queue(db, lecture, [asset.id])
    db.commit()
    return lecture


def _asset_duration(asset: Asset) -> int | None:
    from app.adapters.ffmpeg_adapter import ffmpeg_adapter
    from app.services.storage_service import storage_service

    path = storage_service.backend.local_path(asset.storage_key)
    if not path:
        return None  # remote storage: the job learns the length while reading
    try:
        info = ffmpeg_adapter.probe(path)
    except Exception:  # noqa: BLE001 - unknown length: the job reads up to the limit
        return None
    return int(info.duration) if info.duration else None


def retry(db: Session, lecture: Lecture) -> Lecture:
    if lecture.status not in ("failed",):
        raise LectureError("not_failed", "This lecture is not stopped, so there is nothing to retry.", 409)
    _queue(db, lecture, [lecture.asset_id] if lecture.asset_id else [])
    lecture.error_code = lecture.error_message = None
    db.commit()
    return lecture


def ask(db: Session, user: User, lecture: Lecture, question: str) -> LectureDoubt:
    question = (question or "").strip()
    if len(question) < 3:
        raise LectureError("bad_question", "Type your doubt (at least a few words).")
    if lecture.status != "succeeded":
        raise LectureError("not_ready", "The notes aren't ready yet. Ask once they're done.", 409)
    if not ai_enabled():
        raise LectureError("ai_unavailable", errors.AI_OFF, 503)
    usage.check_doubt(db, user.id)
    items = retrieval.passages([{"transcript": s.transcript, "notes": s.notes} for s in lecture.sections])
    found = retrieval.search(question, items)
    raw = get_ai().text_json(prompts.SYSTEM, prompts.doubt(question, found, lecture.language))
    usage.add(db, user.id, usage.DOUBTS, 1)
    answer = clean.doubt(raw, {int(x["t"]) for x in found})
    doubt = LectureDoubt(lecture_id=lecture.id, user_id=user.id, question=question[:1000], answer=answer)
    db.add(doubt)
    db.commit()
    db.refresh(doubt)
    return doubt


def progress_of(db: Session, lecture: Lecture) -> int:
    if lecture.status == "succeeded":
        return 100
    job = db.get(Job, lecture.job_id) if lecture.job_id else None
    return int(job.progress or 0) if job else 0


def to_dict(db: Session, lecture: Lecture, full: bool = True) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": lecture.id,
        "source": lecture.source,
        "video_id": lecture.video_id,
        "asset_id": lecture.asset_id,
        "title": lecture.title,
        "duration_seconds": lecture.duration_seconds,
        "language": lecture.language,
        "subject": lecture.subject,
        "status": lecture.status,
        "step": lecture.step,
        "progress": progress_of(db, lecture),
        "parts_done": len(lecture.sections),
        "error": {"reason": lecture.error_code, "message": lecture.error_message} if lecture.error_code else None,
        "created_at": lecture.created_at.isoformat() + "Z",
    }
    if full:
        data["notes"] = lecture.notes
    return data


def doubt_dict(d: LectureDoubt) -> dict[str, Any]:
    return {"id": d.id, "question": d.question, **d.answer, "created_at": d.created_at.isoformat() + "Z"}
