"""The AI behind Lecture to Notes: Gemini reads a YouTube clip or a transcript and answers in JSON.

Everything goes through ``get_ai()``; tests install a fake with ``set_ai()``, so no test calls Google.
"""

from __future__ import annotations

import json
import logging
import re
import time
from typing import Any, Protocol

import httpx

from app.core.config import settings
from app.services.lectures import errors
from app.services.lectures.errors import LectureError

logger = logging.getLogger(__name__)


class LectureAI(Protocol):
    def video_json(self, url: str, start: int, end: int, system: str, prompt: str) -> dict[str, Any]:
        """Read seconds [start, end) of a public YouTube video and return the parsed JSON reply."""
        ...

    def text_json(self, system: str, prompt: str) -> dict[str, Any]:
        """Text-only request (no video) returning parsed JSON."""
        ...


def parse_json_reply(text: str) -> dict[str, Any]:
    """The model is asked for JSON only; tolerate a ```json fence or text around one object."""
    cleaned = text.strip()
    fence = re.match(r"^```(?:json)?\s*(.*?)\s*```$", cleaned, re.S)
    if fence:
        cleaned = fence.group(1)
    try:
        value = json.loads(cleaned)
    except ValueError:
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start < 0 or end <= start:
            raise
        value = json.loads(cleaned[start : end + 1])
    if not isinstance(value, dict):
        raise ValueError("expected a JSON object")
    return value


class GeminiLectureAI:
    """Gemini API ``generateContent``. A YouTube URL goes in as ``file_data`` with clip offsets."""

    def __init__(self, transport: httpx.BaseTransport | None = None) -> None:
        self._transport = transport

    @staticmethod
    def enabled() -> bool:
        return bool(settings.GEMINI_API_KEY.strip())

    def video_json(self, url: str, start: int, end: int, system: str, prompt: str) -> dict[str, Any]:
        video_part = {
            "file_data": {"file_uri": url},
            "video_metadata": {
                "start_offset": f"{int(start)}s",
                "end_offset": f"{int(end)}s",
                "fps": settings.LECTURE_VIDEO_FPS,
            },
        }
        return self._generate(system, [video_part, {"text": prompt}], video=True)

    def text_json(self, system: str, prompt: str) -> dict[str, Any]:
        return self._generate(system, [{"text": prompt}], video=False)

    def _generate(self, system: str, parts: list[dict[str, Any]], video: bool) -> dict[str, Any]:
        if not self.enabled():
            raise LectureError("ai_unavailable", errors.AI_OFF, 503)
        config: dict[str, Any] = {"responseMimeType": "application/json", "temperature": 0.2, "maxOutputTokens": 16384}
        if video:
            config["mediaResolution"] = "MEDIA_RESOLUTION_LOW"  # ~66 tokens a frame instead of ~258
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": config,
        }
        url = f"{settings.GEMINI_BASE_URL.rstrip('/')}/{settings.GEMINI_LECTURE_MODEL}:generateContent"
        last: Exception | None = None
        for attempt in range(3):  # network/5xx twice more; a reply that isn't valid JSON once more
            try:
                with httpx.Client(timeout=300 if video else 120, transport=self._transport) as client:
                    res = client.post(url, headers={"x-goog-api-key": settings.GEMINI_API_KEY.strip()}, json=body)
            except httpx.HTTPError as exc:
                last = exc
                time.sleep(settings.AI_RETRY_PAUSE_SECONDS * (attempt + 1))
                continue
            if res.status_code == 429:
                raise LectureError("ai_quota", errors.AI_QUOTA, 429)
            if res.status_code >= 500:
                last = RuntimeError(f"Gemini returned {res.status_code}")
                time.sleep(settings.AI_RETRY_PAUSE_SECONDS * (attempt + 1))
                continue
            if res.status_code >= 400:
                raise self._client_error(res, video)
            try:
                return parse_json_reply(self._text_of(res))
            except ValueError as exc:
                last = exc
                if attempt >= 1:
                    break
        logger.warning("Gemini lecture request failed: %s", last)
        raise LectureError(
            "ai_failed", "Gemini couldn't finish this part right now. Your finished parts are saved; try again.", 502
        )

    @staticmethod
    def _text_of(res: httpx.Response) -> str:
        data = res.json()
        candidates = data.get("candidates") or []
        if not candidates:
            block = (data.get("promptFeedback") or {}).get("blockReason")
            raise LectureError(
                "ai_blocked", f"Gemini refused this lecture{f' ({block})' if block else ''}. Try another video.", 422
            )
        cand = candidates[0]
        if cand.get("finishReason") in ("SAFETY", "RECITATION", "PROHIBITED_CONTENT", "BLOCKLIST"):
            raise LectureError("ai_blocked", "Gemini refused to make notes for this lecture. Try another video.", 422)
        text = "".join(p.get("text", "") for p in (cand.get("content") or {}).get("parts") or [])
        if not text.strip():
            raise ValueError("empty reply")
        return text

    @staticmethod
    def _client_error(res: httpx.Response, video: bool) -> LectureError:
        try:
            message = ((res.json() or {}).get("error") or {}).get("message") or ""
        except ValueError:
            message = res.text[:300]
        low = message.lower()
        if video and any(w in low for w in ("private", "unlisted", "not available", "unavailable", "video", "url")):
            if "private" in low or "unlisted" in low:
                return LectureError("video_private", errors.PRIVATE)
            return LectureError("video_unavailable", f"Gemini couldn't open this video: {message[:200]}", 422)
        if res.status_code in (401, 403):
            return LectureError("ai_unavailable", "The server's Gemini API key was refused.", 503)
        return LectureError("ai_failed", f"Gemini rejected the request: {message[:200]}", 502)


_ai: LectureAI | None = None


def _fake_on() -> bool:
    return settings.LECTURE_FAKE_AI and settings.ENVIRONMENT == "development"


def get_ai() -> LectureAI:
    if _ai is not None:
        return _ai
    if _fake_on():
        from app.services.lectures.fake import DemoLectureAI

        return DemoLectureAI()
    return GeminiLectureAI()


def set_ai(ai: LectureAI | None) -> None:
    """Tests: install a fake provider (or None to restore Gemini)."""
    global _ai
    _ai = ai


def ai_enabled() -> bool:
    return _ai is not None or _fake_on() or GeminiLectureAI.enabled()
