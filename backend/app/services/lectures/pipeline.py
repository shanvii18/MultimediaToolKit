"""The ``lecture_to_notes`` job: read the lecture part by part, save each part, then combine.

Steps (each shown to the student as progress):
1. YouTube: Gemini reads each 15-minute part of the public video (clip offsets, 1 frame / 5 s, low media
   resolution) and returns a timestamped transcript plus topic notes. Upload: the existing transcription
   (cloud Whisper first, local Whisper as fallback) in 10-minute pieces, then Gemini writes topic notes
   from the text only.
2. Every finished part is saved in ``lecture_sections`` straight away, so a retry continues from there.
3. One text-only request turns the topic notes into the revision sheet and the exam questions.
4. Diagrams are checked; an invalid one gets one repair request, then becomes a bulleted list.
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any

from app.core.clock import utcnow
from app.core.config import settings
from app.engines.base import ConversionError, JobContext
from app.models.entities import Lecture, LectureSection
from app.services.lectures import clean, diagrams, errors, prompts, usage, youtube
from app.services.lectures.ai import get_ai
from app.services.lectures.errors import LectureError

logger = logging.getLogger(__name__)

TRANSCRIBE_CHUNK_SECONDS = 600


def run(ctx: JobContext) -> None:
    db = ctx.db
    lecture = db.get(Lecture, ctx.params.get("lecture_id"))
    if lecture is None or lecture.user_id != ctx.job.user_id:
        raise ConversionError("This lecture no longer exists.", code="NOT_FOUND")
    lecture.status, lecture.error_code, lecture.error_message = "running", None, None
    db.commit()
    try:
        if lecture.source == "youtube":
            _read_youtube(ctx, lecture)
        else:
            _read_upload(ctx, lecture)
        _combine(ctx, lecture)
    except LectureError as exc:
        db.rollback()
        lecture = db.get(Lecture, lecture.id)
        assert lecture is not None
        lecture.status, lecture.error_code, lecture.error_message = "failed", exc.reason, exc.message
        lecture.step = "Stopped"
        db.commit()
        raise ConversionError(exc.message, code=exc.reason.upper()) from exc
    except Exception:
        db.rollback()
        lecture = db.get(Lecture, lecture.id)
        if lecture is not None:
            lecture.status, lecture.error_code = "failed", "internal"
            lecture.error_message = "Something went wrong while making the notes. Your finished parts are saved."
            lecture.step = "Stopped"
            db.commit()
        raise


def _step(ctx: JobContext, lecture: Lecture, percent: float, text: str) -> None:
    lecture.step = text[:120]
    ctx.progress(percent, text)  # commits


def _saved(lecture: Lecture) -> dict[int, LectureSection]:
    return {s.idx: s for s in lecture.sections}


# ---------------------------------------------------------------- YouTube
def _read_youtube(ctx: JobContext, lecture: Lecture) -> None:
    assert lecture.video_id
    url = youtube.watch_url(lecture.video_id)
    size = settings.LECTURE_SECTION_SECONDS
    limit = min(lecture.duration_seconds or settings.LECTURE_MAX_SECONDS, settings.LECTURE_MAX_SECONDS)
    count = max(1, -(-limit // size))
    known_length = lecture.duration_seconds is not None
    ai = get_ai()
    for idx in range(count):
        start, end = idx * size, min((idx + 1) * size, limit)
        saved = _saved(lecture).get(idx)
        if saved is None:
            _step(ctx, lecture, 5 + 70 * idx / count, f"Reading part {idx + 1} of {count} ({_mm(start)}–{_mm(end)})")
            usage.check_video(ctx.db, lecture.user_id, end - start)
            raw = ai.video_json(
                url,
                start,
                end,
                prompts.SYSTEM,
                prompts.section_from_video(start, end, lecture.language, lecture.subject),
            )
            usage.add(ctx.db, lecture.user_id, usage.VIDEO, end - start)
            lecture.video_seconds_used += end - start
            data = clean.section(raw, start, end, lecture.duration_seconds)
            if not data["has_speech"] and idx == 0:
                raise LectureError("no_speech", errors.NO_SPEECH, 422)
            saved = _save_section(ctx, lecture, idx, start, end, data)
        if not known_length and not _reaches_end(saved, end):
            break  # without the YouTube API we learn the length here: speech stopped before this part ended
    _finish_length(lecture)


def _reaches_end(section: LectureSection, end: int) -> bool:
    last = max((x["t"] for x in section.transcript or []), default=0)
    return last >= end - 90


def _save_section(
    ctx: JobContext, lecture: Lecture, idx: int, start: int, end: int, data: dict[str, Any]
) -> LectureSection:
    if not lecture.title and data.get("lecture_title"):
        lecture.title = data["lecture_title"]
    section = LectureSection(
        lecture_id=lecture.id,
        idx=idx,
        start_seconds=start,
        end_seconds=end,
        transcript=data["transcript"],
        notes={"topics": data["topics"], "diagram": data["diagram"], "has_speech": data["has_speech"]},
    )
    ctx.db.add(section)
    ctx.db.commit()
    ctx.db.refresh(lecture)
    return section


def _finish_length(lecture: Lecture) -> None:
    if lecture.duration_seconds:
        return
    last = max((x["t"] for s in lecture.sections for x in s.transcript or []), default=0)
    lecture.duration_seconds = min(last + 30, settings.LECTURE_MAX_SECONDS) if last else None


# ---------------------------------------------------------------- uploads
def _read_upload(ctx: JobContext, lecture: Lecture) -> None:
    from app.adapters.ffmpeg_adapter import ffmpeg_adapter
    from app.adapters.whisper_adapter import whisper_adapter

    size = settings.LECTURE_SECTION_SECONDS
    duration = lecture.duration_seconds or settings.LECTURE_MAX_SECONDS
    count = max(1, -(-duration // size))
    saved = _saved(lecture)
    lines: list[dict[str, Any]] = []
    if len(saved) < count:
        if not any(s.transcript for s in saved.values()):
            media = ctx.input_path(0)
            pieces = max(1, -(-duration // TRANSCRIBE_CHUNK_SECONDS))
            for i in range(pieces):
                _step(ctx, lecture, 5 + 45 * i / pieces, f"Transcribing part {i + 1} of {pieces}")
                wav = ctx.tmp(f"chunk_{i}.wav")
                start = i * TRANSCRIBE_CHUNK_SECONDS
                ffmpeg_adapter.run_ffmpeg(
                    [
                        "-ss",
                        str(start),
                        "-t",
                        str(TRANSCRIBE_CHUNK_SECONDS),
                        "-i",
                        media,
                        "-vn",
                        "-ac",
                        "1",
                        "-ar",
                        "16000",
                        wav,
                    ],
                    wav,
                )
                if not os.path.exists(wav) or os.path.getsize(wav) < 1000:
                    break
                result = whisper_adapter.transcribe(wav)
                lines += [{"t": int(start + seg.start), "text": seg.text} for seg in result.segments if seg.text]
            if not lines:
                raise LectureError("no_speech", errors.NO_SPEECH, 422)
        else:
            lines = [x for s in sorted(saved.values(), key=lambda s: s.idx) for x in s.transcript or []]
    ai = get_ai()
    for idx in range(count):
        if idx in _saved(lecture):
            continue
        start, end = idx * size, min((idx + 1) * size, duration)
        part = [x for x in lines if start <= x["t"] < end]
        if not part:
            continue
        _step(ctx, lecture, 50 + 25 * idx / count, f"Writing notes for part {idx + 1} of {count}")
        raw = ai.text_json(prompts.SYSTEM, prompts.section_from_transcript(part, lecture.language, lecture.subject))
        usage.add(ctx.db, lecture.user_id, usage.REQUESTS, 1)
        data = clean.section(raw, start, end, lecture.duration_seconds)
        data["transcript"] = part  # the real transcript, not the model's copy
        data["has_speech"] = True
        _save_section(ctx, lecture, idx, start, end, data)
    if not lecture.sections:
        raise LectureError("no_speech", errors.NO_SPEECH, 422)


# ---------------------------------------------------------------- combine
def _combine(ctx: JobContext, lecture: Lecture) -> None:
    sections = sorted(lecture.sections, key=lambda s: s.idx)
    if not any((s.notes or {}).get("topics") for s in sections):
        raise LectureError("no_speech", errors.NO_SPEECH, 422)
    duration = lecture.duration_seconds or max(s.end_seconds for s in sections)
    long_notes = []
    for s in sections:
        for topic in (s.notes or {}).get("topics") or []:
            topic = dict(topic)
            if topic.get("t") is not None and not 0 <= topic["t"] <= duration:
                topic["t"] = None
            long_notes.append(topic)

    _step(ctx, lecture, 80, "Writing the revision sheet and exam questions")
    digest = [
        {
            "t": t.get("t"),
            "title": t["title"],
            "explanation": t["explanation"][:600],
            "points": t["points"][:8],
            "definitions": t["definitions"][:6],
            "formulas": t["formulas"][:4],
        }
        for t in long_notes
    ]
    ai = get_ai()
    raw = ai.text_json(prompts.SYSTEM, prompts.summary(digest, lecture.title or "", lecture.language, lecture.subject))
    usage.add(ctx.db, lecture.user_id, usage.REQUESTS, 1)
    summary = clean.summary(raw, duration)
    if not summary["short"]["key_points"] and not summary["short"]["summary"]:
        raise LectureError("ai_failed", "Gemini didn't return a revision sheet. Please try again.", 502)

    _step(ctx, lecture, 92, "Checking diagrams")
    # Flowcharts from each part plus the lecture-wide ones from the revision sheet; at most 6, no repeats.
    candidates: list[tuple[Any, Any]] = []
    for s in sections:
        graph = (s.notes or {}).get("diagram")
        if graph:
            candidates.append((graph, graph.get("t") if isinstance(graph, dict) else None))
    for graph in summary["flowcharts"]:
        candidates.append((graph, clean._t(graph.get("t"), 0, duration)))
    drawn: list[dict[str, Any]] = []
    seen: set[str] = set()
    repairs = 0
    for graph, t in candidates:
        if len(drawn) >= 6:
            break
        key = (graph.get("title") or "").strip().lower() if isinstance(graph, dict) else ""
        if key and key in seen:
            continue
        if key:
            seen.add(key)
        problem = diagrams.problem(graph)
        if problem and repairs < 2:  # one repair attempt each (two at most), then a bulleted list
            repairs += 1
            try:
                fixed = ai.text_json(prompts.SYSTEM, prompts.repair_diagram(graph, problem)).get("diagram")
                usage.add(ctx.db, lecture.user_id, usage.REQUESTS, 1)
                if diagrams.problem(fixed) is None:
                    graph = fixed
            except LectureError:
                pass
        if t is not None and not 0 <= t <= duration:
            t = None
        drawn.append(diagrams.build(graph, t))

    covered = max(s.end_seconds for s in sections)
    notes = {
        "title": lecture.title or summary["title"] or "Lecture notes",
        "duration_seconds": duration,
        "short": summary["short"],
        "long": long_notes,
        "diagrams": [d for d in drawn if d["mermaid"] or d["points"]],
        "mind_map": summary["mind_map"] or clean.mind_map_from_topics(lecture.title or summary["title"], long_notes),
        "memory_tricks": summary["memory_tricks"],
        "questions": summary["questions"],
        "coverage_note": (
            f"These notes cover the first {settings.LECTURE_MAX_SECONDS // 60} minutes of the video."
            if lecture.duration_seconds is None and covered >= settings.LECTURE_MAX_SECONDS
            else None
        ),
        "prompt_version": lecture.prompt_version,
    }
    lecture.title = notes["title"]
    lecture.notes = notes
    lecture.status, lecture.step, lecture.completed_at = "succeeded", "Done", utcnow()
    ctx.db.commit()
    ctx.add_text_output(json.dumps(notes, ensure_ascii=False, indent=1), "lecture-notes.json", "document")


def _mm(seconds: int) -> str:
    return prompts._mmss(seconds)
