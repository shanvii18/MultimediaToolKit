"""Turn the model's JSON into safe, bounded data: right types, short strings, timestamps inside the video.

Nothing from the model is trusted: anything malformed is dropped rather than shown.
"""

from __future__ import annotations

from typing import Any


def _s(value: Any, limit: int = 2000) -> str:
    return value.strip()[:limit] if isinstance(value, str) else ""


def _t(value: Any, low: int, high: int) -> int | None:
    """A timestamp in seconds, or None when missing or outside [low, high].
    Accepts seconds (75, "75") and clock text ("01:15", "1:02:03")."""
    try:
        if isinstance(value, str) and ":" in value:
            parts = [float(p) for p in value.strip().split(":")]
            if len(parts) > 3 or any(p < 0 for p in parts) or any(p >= 60 for p in parts[1:]):
                return None
            t = 0
            for p in parts:
                t = t * 60 + int(p)
        else:
            t = int(float(value))
    except (TypeError, ValueError):
        return None
    return t if low <= t <= high else None


def _list(value: Any, limit: int) -> list[Any]:
    return value[:limit] if isinstance(value, list) else []


def formula(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict) or not _s(raw.get("latex"), 400):
        return None
    symbols = [
        {"symbol": _s(x.get("symbol"), 40), "meaning": _s(x.get("meaning"), 200)}
        for x in _list(raw.get("symbols"), 15)
        if isinstance(x, dict) and _s(x.get("symbol"), 40)
    ]
    return {"latex": _s(raw.get("latex"), 400), "meaning": _s(raw.get("meaning"), 400), "symbols": symbols}


def _relative_fix(values: list[int | None], start: int, end: int) -> int:
    """Gemini may count a clip's timestamps from the clip start. If every timestamp of a later section is
    below the clip start but fits inside the clip length, shift them by the clip start."""
    present = [v for v in values if v is not None]
    if start > 0 and present and max(present) < start and max(present) <= (end - start) + 30:
        return start
    return 0


def section(raw: dict[str, Any], start: int, end: int, duration: int | None) -> dict[str, Any]:
    """Clean one section reply. Timestamps outside [start, end] (and the video length) are dropped."""
    lines_raw = [x for x in _list(raw.get("transcript"), 400) if isinstance(x, dict)]
    topics_raw = [x for x in _list(raw.get("topics"), 25) if isinstance(x, dict)]
    probe = [_t(x.get("t"), 0, 10**6) for x in lines_raw] + [_t(x.get("t"), 0, 10**6) for x in topics_raw]
    shift = _relative_fix(probe, start, end)
    high = min(end + 5, duration) if duration else end + 5

    def ts(v: Any) -> int | None:
        t = _t(v, 0, 10**6)
        return _t(t + shift, max(0, start - 5), high) if t is not None else None

    transcript: list[dict[str, Any]] = []
    for x in lines_raw:
        t, text = ts(x.get("t")), _s(x.get("text"), 1500)
        if t is not None and text:
            transcript.append({"t": t, "text": text})
    transcript.sort(key=lambda x: int(x["t"]))

    topics = []
    for x in topics_raw:
        title = _s(x.get("title"), 200)
        if not title:
            continue
        topics.append(
            {
                "title": title,
                "t": ts(x.get("t")),
                "explanation": _s(x.get("explanation"), 3000),
                "points": [_s(p, 500) for p in _list(x.get("points"), 20) if _s(p, 500)],
                "definitions": [
                    {"term": _s(d.get("term"), 120), "meaning": _s(d.get("meaning"), 600)}
                    for d in _list(x.get("definitions"), 15)
                    if isinstance(d, dict) and _s(d.get("term"), 120)
                ],
                "examples": [_s(e, 800) for e in _list(x.get("examples"), 10) if _s(e, 800)],
                "formulas": [f for f in (formula(r) for r in _list(x.get("formulas"), 10)) if f],
            }
        )
    diagram = raw.get("diagram") if isinstance(raw.get("diagram"), dict) else None
    if diagram is not None:
        diagram = dict(diagram)
        diagram["t"] = ts(diagram.get("t"))
    return {
        "has_speech": raw.get("has_speech") is not False and bool(transcript or topics),
        "lecture_title": _s(raw.get("lecture_title"), 200),
        "transcript": transcript,
        "topics": topics,
        "diagram": diagram,
    }


def summary(raw: dict[str, Any], duration: int) -> dict[str, Any]:
    short: dict[str, Any] = raw["short_notes"] if isinstance(raw.get("short_notes"), dict) else {}
    qs: dict[str, Any] = raw["questions"] if isinstance(raw.get("questions"), dict) else {}

    def questions(key: str, limit: int) -> list[dict[str, Any]]:
        out = []
        for x in _list(qs.get(key), limit):
            if isinstance(x, dict) and _s(x.get("q"), 600) and _s(x.get("a"), 6000):
                out.append({"q": _s(x.get("q"), 600), "a": _s(x.get("a"), 6000), "t": _t(x.get("t"), 0, duration)})
        return out

    return {
        "title": _s(raw.get("title"), 200),
        "short": {
            "summary": _s(short.get("summary"), 2000),
            "key_points": [
                {"text": _s(x.get("text"), 500), "t": _t(x.get("t"), 0, duration)}
                for x in _list(short.get("key_points"), 20)
                if isinstance(x, dict) and _s(x.get("text"), 500)
            ],
            "must_remember": [
                {"term": _s(x.get("term"), 120), "meaning": _s(x.get("meaning"), 400)}
                for x in _list(short.get("must_remember"), 20)
                if isinstance(x, dict) and _s(x.get("term"), 120)
            ],
            "formulas": [f for f in (formula(r) for r in _list(short.get("formulas"), 15)) if f],
        },
        "mind_map": mind_map(raw.get("mind_map"), duration),
        "flowcharts": [g for g in _list(raw.get("flowcharts"), 3) if isinstance(g, dict)],
        "memory_tricks": [
            {"trick": _s(x.get("trick"), 300), "helps_with": _s(x.get("helps_with"), 200)}
            for x in _list(raw.get("memory_tricks"), 6)
            if isinstance(x, dict) and _s(x.get("trick"), 300)
        ],
        "questions": {
            "two_marks": questions("two_marks", 10),
            "five_marks": questions("five_marks", 8),
            "ten_marks": questions("ten_marks", 4),
        },
    }


def mind_map(raw: Any, duration: int) -> dict[str, Any] | None:
    """{center, branches: [{label, t, children}]}, or None when there is too little to draw."""
    if not isinstance(raw, dict):
        return None
    center = _s(raw.get("center"), 80)
    branches = []
    for b in _list(raw.get("branches"), 7):
        if isinstance(b, dict) and _s(b.get("label"), 80):
            children = [_s(c, 90) for c in _list(b.get("children"), 5) if _s(c, 90)]
            branches.append({"label": _s(b.get("label"), 80), "t": _t(b.get("t"), 0, duration), "children": children})
    if not center or len(branches) < 2:
        return None
    return {"center": center, "branches": branches}


def mind_map_from_topics(title: str, topics: list[dict[str, Any]]) -> dict[str, Any] | None:
    """A mind map built from the long notes, for when the model didn't give one."""
    branches = [
        {"label": t["title"][:80], "t": t.get("t"), "children": [p[:90] for p in t.get("points", [])[:3]]}
        for t in topics[:7]
        if t.get("title")
    ]
    if len(branches) < 2:
        return None
    return {"center": (title or "Lecture")[:80], "branches": branches}


def doubt(raw: dict[str, Any], allowed: set[int]) -> dict[str, Any]:
    """An answer only counts as 'from the lecture' when it cites at least one excerpt we actually sent."""
    stamps = sorted({t for t in (_t(v, 0, 10**6) for v in _list(raw.get("timestamps"), 10)) if t in allowed})
    answer = _s(raw.get("answer"), 4000)
    outside = _s(raw.get("outside_answer"), 4000)
    in_lecture = bool(raw.get("in_lecture")) and bool(answer) and bool(stamps)
    if not in_lecture:
        outside = outside or answer
        answer, stamps = "", []
    return {"in_lecture": in_lecture, "answer": answer, "timestamps": stamps, "outside_answer": outside}
