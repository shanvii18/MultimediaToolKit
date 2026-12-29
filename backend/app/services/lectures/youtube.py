"""YouTube links: parse the video id and check the video before any Gemini call.

Nothing is downloaded and no transcript is scraped. With YOUTUBE_API_KEY (free, YouTube Data API v3) we
learn the exact length and whether the video is public, private or unlisted. Without it, YouTube's public
oEmbed endpoint confirms the video exists and isn't private; the length is then learned while reading.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlparse

import httpx

from app.core.config import settings
from app.services.lectures import errors
from app.services.lectures.errors import LectureError

_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be", "www.youtu.be"}

# Tests swap this for an httpx.MockTransport.
transport: httpx.BaseTransport | None = None


@dataclass
class VideoInfo:
    video_id: str
    title: str | None
    duration_seconds: int | None  # None when no YouTube API key is configured


def parse_video_id(url: str) -> str | None:
    raw = (url or "").strip()
    if not raw:
        return None
    if _ID.match(raw):
        return raw
    if "://" not in raw:
        raw = "https://" + raw
    try:
        u = urlparse(raw)
    except ValueError:
        return None
    if u.scheme not in ("http", "https") or (u.hostname or "").lower() not in _HOSTS:
        return None
    host = (u.hostname or "").lower()
    parts = [p for p in u.path.split("/") if p]
    candidate: str | None = None
    if host.endswith("youtu.be"):
        candidate = parts[0] if parts else None
    elif parts and parts[0] == "watch":
        candidate = (parse_qs(u.query).get("v") or [""])[0]
    elif len(parts) >= 2 and parts[0] in ("shorts", "embed", "live", "v"):
        candidate = parts[1]
    return candidate if candidate and _ID.match(candidate) else None


def watch_url(video_id: str) -> str:
    return f"https://www.youtube.com/watch?v={video_id}"


def parse_iso_duration(value: str) -> int | None:
    """'PT1H2M3S' -> 3723."""
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", value or "")
    if not m:
        return None
    d, h, mi, s = (int(x or 0) for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + s


def _client() -> httpx.Client:
    mock = transport
    if mock is None and settings.LECTURE_FAKE_AI and settings.ENVIRONMENT == "development":
        mock = httpx.MockTransport(lambda req: httpx.Response(200, json={"title": "Binary Search (demo)"}))
    return httpx.Client(timeout=20, transport=mock)


def check_video(video_id: str) -> VideoInfo:
    """Raise LectureError for private, unlisted, unavailable, live or too-long videos."""
    if settings.YOUTUBE_API_KEY.strip():
        return _check_with_api(video_id)
    return _check_with_oembed(video_id)


def _check_with_api(video_id: str) -> VideoInfo:
    try:
        with _client() as c:
            res = c.get(
                "https://www.googleapis.com/youtube/v3/videos",
                params={"part": "snippet,contentDetails,status", "id": video_id, "key": settings.YOUTUBE_API_KEY},
            )
    except httpx.HTTPError:
        return _check_with_oembed(video_id)  # the Data API is a nice-to-have; never block on it
    if res.status_code != 200:
        return _check_with_oembed(video_id)
    items = (res.json() or {}).get("items") or []
    if not items:
        raise LectureError("video_unavailable", errors.UNAVAILABLE, 404)
    item = items[0]
    privacy = (item.get("status") or {}).get("privacyStatus")
    if privacy == "private":
        raise LectureError("video_private", errors.PRIVATE)
    if privacy == "unlisted":
        raise LectureError("video_unlisted", errors.UNLISTED)
    if (item.get("snippet") or {}).get("liveBroadcastContent") in ("live", "upcoming"):
        raise LectureError("video_live", errors.LIVE)
    duration = parse_iso_duration((item.get("contentDetails") or {}).get("duration") or "")
    if duration and duration > settings.LECTURE_MAX_SECONDS:
        raise LectureError("video_too_long", errors.too_long(round(duration / 60), settings.LECTURE_MAX_SECONDS // 60))
    return VideoInfo(video_id, (item.get("snippet") or {}).get("title"), duration)


def _check_with_oembed(video_id: str) -> VideoInfo:
    try:
        with _client() as c:
            res = c.get("https://www.youtube.com/oembed", params={"url": watch_url(video_id), "format": "json"})
    except httpx.HTTPError:
        return VideoInfo(video_id, None, None)  # can't check: Gemini will tell us if it can't read it
    if res.status_code in (401, 403):
        raise LectureError("video_private", errors.PRIVATE)
    if res.status_code in (400, 404):
        raise LectureError("video_unavailable", errors.UNAVAILABLE, 404)
    title = None
    if res.status_code == 200:
        try:
            title = (res.json() or {}).get("title")
        except ValueError:
            title = None
    return VideoInfo(video_id, title, None)
