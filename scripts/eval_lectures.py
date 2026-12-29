"""Evaluate Lecture to Notes on real lectures (D61). Writes results/lecture_eval.md with measured numbers only.

Usage (against a running server with a Gemini key):
    MTK_API=https://mtk-backend.onrender.com MTK_TOKEN=<access token> python scripts/eval_lectures.py eval/lectures.json

eval/lectures.json (see eval/lectures.example.json) lists 5 public lectures from different subjects, each
with key points written by hand and doubts, some of which the lecture does not cover.

Measured automatically:
- key points covered: a hand-written point counts as covered when most of its words appear in the notes
  (a rough check: read the report and correct any you disagree with);
- diagrams drawable: diagrams with valid Mermaid / all diagrams (the rest were shown as lists);
- doubts: whether "from the lecture" vs "outside this lecture" matched what you expected.
Checked by you (the report leaves a column to fill in): wrong statements, and whether 5 sampled timestamps
really point at the right moment in the video.
"""

from __future__ import annotations

import json
import os
import random
import re
import sys
import time
import urllib.request
from pathlib import Path

API = os.environ.get("MTK_API", "http://127.0.0.1:8000").rstrip("/")
TOKEN = os.environ.get("MTK_TOKEN", "")
WORD = re.compile(r"[0-9a-z\u0900-\u097f]+")


def call(method: str, path: str, body: dict | None = None) -> dict | list:
    if not API.startswith(("http://", "https://")):
        raise SystemExit("MTK_API must be an http(s) URL")
    req = urllib.request.Request(
        API + path,
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={
            "Authorization": f"Bearer {TOKEN}",
            "Content-Type": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=120) as res:
        return json.loads(res.read() or b"null")


def words(text: str) -> set[str]:
    return {w for w in WORD.findall(text.lower()) if len(w) > 2}


def notes_text(notes: dict) -> str:
    parts = [
        notes["short"]["summary"],
        *(k["text"] for k in notes["short"]["key_points"]),
    ]
    for t in notes["long"]:
        parts += [
            t["title"],
            t["explanation"],
            *t["points"],
            *(d["term"] + " " + d["meaning"] for d in t["definitions"]),
        ]
    return " ".join(parts)


def covered(point: str, text_words: set[str]) -> bool:
    need = words(point)
    return bool(need) and len(need & text_words) / len(need) >= 0.6


def run_one(item: dict) -> dict:
    lec = call(
        "POST",
        "/api/v1/study/lectures",
        {
            "url": item["url"],
            "language": item.get("language", "english"),
            "subject": item.get("subject"),
        },
    )
    started = time.time()
    while lec["status"] in ("queued", "running"):
        time.sleep(10)
        lec = call("GET", f"/api/v1/study/lectures/{lec['id']}")
    seconds = round(time.time() - started)
    if lec["status"] != "succeeded":
        return {"item": item, "error": lec.get("error"), "seconds": seconds}
    notes = lec["notes"]
    text_words = words(notes_text(notes))
    points = [(p, covered(p, text_words)) for p in item["key_points"]]
    doubts = []
    for d in item.get("doubts", []):
        ans = call(
            "POST", f"/api/v1/study/lectures/{lec['id']}/doubts", {"question": d["q"]}
        )
        doubts.append((d, ans))
    stamps = [
        (k["t"], k["text"]) for k in notes["short"]["key_points"] if k["t"] is not None
    ]
    stamps += [(t["t"], t["title"]) for t in notes["long"] if t["t"] is not None]
    random.seed(lec["id"])
    sample = random.sample(stamps, min(5, len(stamps)))
    return {
        "item": item,
        "lecture": lec,
        "points": points,
        "doubts": doubts,
        "sample": sample,
        "seconds": seconds,
    }


def mmss(t: int) -> str:
    return f"{t // 60}:{t % 60:02d}"


def report(results: list[dict]) -> str:
    lines = [
        "# Lecture to Notes: evaluation",
        "",
        f"Server: {API}. Measured by scripts/eval_lectures.py.",
        "",
    ]
    lines += [
        "| Lecture | Subject | Key points covered | Diagrams drawable | Doubts matched | Time | Wrong statements (fill in) |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in results:
        it = r["item"]
        if "error" in r:
            lines.append(
                f"| {it['url']} | {it.get('subject', '')} | failed: {r['error']} | | | {r['seconds']} s | |"
            )
            continue
        n = r["lecture"]["notes"]
        cov = sum(c for _, c in r["points"])
        dia = sum(1 for d in n["diagrams"] if d["mermaid"])
        match = sum(1 for d, a in r["doubts"] if a["in_lecture"] == d["in_lecture"])
        lines.append(
            f"| {r['lecture']['title']} | {it.get('subject', '')} | {cov}/{len(r['points'])} | {dia}/{len(n['diagrams'])} "
            f"| {match}/{len(r['doubts'])} | {r['seconds']} s | |"
        )
    for r in results:
        if "error" in r:
            continue
        lines += ["", f"## {r['lecture']['title']}", "", "Key points:"]
        lines += [f"- [{'x' if c else ' '}] {p}" for p, c in r["points"]]
        lines += ["", "Doubts (expected → got):"]
        for d, a in r["doubts"]:
            got = (
                "from the lecture " + ", ".join(mmss(t) for t in a["timestamps"])
                if a["in_lecture"]
                else "outside"
            )
            lines.append(
                f"- {d['q']}: expected {'from the lecture' if d['in_lecture'] else 'outside'} → {got}"
            )
        lines += ["", "Timestamps to check by clicking them (right moment? yes/no):"]
        lines += [f"- {mmss(t)} {text[:80]}: " for t, text in r["sample"]]
    return "\n".join(lines) + "\n"


def main() -> None:
    if not TOKEN or len(sys.argv) != 2:
        raise SystemExit(__doc__)
    items = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    results = [run_one(it) for it in items]
    out = Path(__file__).resolve().parents[1] / "results" / "lecture_eval.md"
    out.write_text(report(results), encoding="utf-8")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
