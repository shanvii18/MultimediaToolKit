"""Find the parts of a lecture that match a question (BM25 keyword ranking, no AI call, no extra service).

The transcript is grouped into ~45-second passages; the topic notes are passages too. Only the best few
are sent to Gemini with the question, never the whole video again.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any

_WORD = re.compile(r"[0-9a-z\u0900-\u097f]+")
_STOP = set(
    [
        "a",
        "an",
        "the",
        "is",
        "are",
        "was",
        "were",
        "be",
        "to",
        "of",
        "in",
        "on",
        "for",
        "and",
        "or",
        "what",
        "why",
        "how",
        "when",
        "which",
        "who",
        "does",
        "do",
        "did",
        "it",
        "this",
        "that",
        "kya",
        "kyu",
        "kyun",
        "kaise",
        "hai",
        "hain",
        "ka",
        "ki",
        "ke",
        "ko",
        "se",
        "mein",
        "me",
        "par",
        "aur",
        "ya",
        "to",
        "bhi",
    ]
)


def tokens(text: str) -> list[str]:
    return [w for w in _WORD.findall(text.lower()) if w not in _STOP and len(w) > 1]


def passages(sections: list[dict[str, Any]], window: int = 45) -> list[dict[str, Any]]:
    """[{t, text}] passages from saved sections (transcript windows + topic notes)."""
    out: list[dict[str, Any]] = []
    for sec in sections:
        current: dict[str, Any] | None = None
        for line in sec.get("transcript") or []:
            if current is None or line["t"] - current["t"] >= window:
                current = {"t": line["t"], "text": line["text"]}
                out.append(current)
            else:
                current["text"] += " " + line["text"]
        for topic in (sec.get("notes") or {}).get("topics") or []:
            if topic.get("t") is None:
                continue
            body = " ".join(
                [topic.get("title", ""), topic.get("explanation", ""), *topic.get("points", [])]
                + [f"{d['term']}: {d['meaning']}" for d in topic.get("definitions", [])]
            )
            out.append({"t": topic["t"], "text": body[:1500]})
    return out


def search(question: str, items: list[dict[str, Any]], k: int = 6) -> list[dict[str, Any]]:
    """The ``k`` best passages for ``question`` (score > 0), in lecture order."""
    query = tokens(question)
    if not query or not items:
        return []
    docs = [tokens(x["text"]) for x in items]
    n = len(docs)
    avg = sum(len(d) for d in docs) / n or 1.0
    df: Counter[str] = Counter()
    for d in docs:
        df.update(set(d))
    k1, b = 1.5, 0.75
    scored = []
    for item, doc in zip(items, docs, strict=True):
        tf = Counter(doc)
        score = 0.0
        for q in set(query):
            if not tf[q]:
                continue
            idf = math.log(1 + (n - df[q] + 0.5) / (df[q] + 0.5))
            score += idf * tf[q] * (k1 + 1) / (tf[q] + k1 * (1 - b + b * len(doc) / avg))
        if score > 0:
            scored.append((score, item))
    best = [item for _, item in sorted(scored, key=lambda x: -x[0])[:k]]
    return sorted(best, key=lambda x: x["t"])
