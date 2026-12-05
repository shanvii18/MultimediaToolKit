"""Measure the result-cache speed-up: the same request processed fresh vs answered from the cache.

Needs an API started with RESULT_CACHE=true and a reachable Redis (REDIS_URL), e.g. `docker compose up`
(Compose enables both). For each light conversion it sends one request with `Cache-Control: no-cache`
(forces real processing and stores the result) and then the identical request several times (cache hits).
Time is measured click -> result ready, as the client sees it.

    python scripts/bench_cache.py --api http://localhost:8000 --hits 5

Writes results/cache_speedup.json and results/cache_speedup.md. Standard library only.
"""

from __future__ import annotations

import argparse
import json
import platform
import statistics
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from smoke_test import json_request, multipart, request  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"

# (label, conversion, mode, demo input file or None for text, extra params)
CASES: list[tuple[str, str, str, str | None, dict[str, Any]]] = [
    ("Video -> Audio (extract)", "video_to_audio", "extract", "talk.mp4", {}),
    ("Image -> Text (OCR)", "image_to_text", "ocr", "sign.png", {}),
    ("Text -> Image (poster)", "text_to_image", "poster", None, {"text": "Cache benchmark poster"}),
    ("Audio -> Text (Whisper transcribe)", "audio_to_text", "transcribe", "speech.wav", {}),  # a slow, model-bound mode
]


def timed_job(api: str, token: str, body: dict[str, Any], fresh: bool, timeout: float) -> tuple[float, dict]:
    """Submit one job and wait for it; return (seconds click -> result, final job)."""
    headers = {"Cache-Control": "no-cache"} if fresh else {}
    t0 = time.perf_counter()
    status, job = json_request("POST", f"{api}/api/v1/jobs", token, body, headers=headers)
    if status != 200:
        raise RuntimeError(f"POST /jobs -> HTTP {status}: {job}")
    deadline = time.monotonic() + timeout
    while job["status"] not in ("succeeded", "failed", "cancelled"):
        if time.monotonic() > deadline:
            raise RuntimeError(f"job {job['id']} timed out")
        time.sleep(0.1)
        _, job = json_request("GET", f"{api}/api/v1/jobs/{job['id']}", token)
    if job["status"] != "succeeded":
        raise RuntimeError(f"job failed: {job.get('error_code')}: {job.get('error_message')}")
    return time.perf_counter() - t0, job


def main() -> int:
    parser = argparse.ArgumentParser(description="Measure result-cache speed-up.")
    parser.add_argument("--api", default="http://localhost:8000")
    parser.add_argument("--hits", type=int, default=5, help="cached repetitions per conversion")
    parser.add_argument("--fresh", type=int, default=3, help="fresh (no-cache) runs per conversion")
    parser.add_argument("--timeout", type=float, default=300)
    parser.add_argument("--redis-note", default="", help="free text recorded with the results (e.g. Redis used)")
    args = parser.parse_args()
    api = args.api.rstrip("/")

    _, auth = json_request(
        "POST",
        f"{api}/api/v1/auth/signup",
        payload={"email": f"cache-bench-{time.time_ns()}@example.com", "password": "bench-pass-9431"},
    )
    token = auth["token"]

    rows = []
    for label, tool, mode, filename, extra in CASES:
        inputs: list[str] = []
        if filename:
            body, ctype = multipart("file", ROOT / "demo-files" / filename)
            st, raw, _ = request("POST", f"{api}/api/v1/media", token, body, ctype, timeout=120)
            if st != 200:
                print(f"upload {filename} failed: HTTP {st}")
                return 1
            inputs = [json.loads(raw)["id"]]
        payload = {"tool": tool, "input_asset_ids": inputs, "params_json": {"mode": mode, **extra}}

        fresh = [timed_job(api, token, payload, True, args.timeout)[0] for _ in range(args.fresh)]
        hits, cached_from = [], set()
        for _ in range(args.hits):
            seconds, job = timed_job(api, token, payload, False, args.timeout)
            hits.append(seconds)
            cached_from.add(job.get("cached_from"))
        if None in cached_from:
            print(f"{label}: a repeat was NOT served from the cache; is RESULT_CACHE=true and Redis reachable?")
            return 1
        fresh_med, hit_med = statistics.median(fresh), statistics.median(hits)
        row = {
            "conversion": label,
            "fresh_median_s": round(fresh_med, 3),
            "cached_median_s": round(hit_med, 3),
            "speedup_x": round(fresh_med / hit_med, 1),
            "fresh_runs": [round(x, 3) for x in fresh],
            "cached_runs": [round(x, 3) for x in hits],
        }
        rows.append(row)
        print(f"{label:<28} fresh {fresh_med:7.3f} s   cached {hit_med:7.3f} s   x{row['speedup_x']}")

    summary = {
        "measured_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "api": api,
        "machine": f"{platform.system()} {platform.release()}, {platform.processor() or platform.machine()}",
        "redis": args.redis_note or "see REDIS_URL of the server",
        "fresh_runs_per_case": args.fresh,
        "cached_runs_per_case": args.hits,
        "rows": rows,
    }
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "cache_speedup.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    lines = [
        "# Result cache speed-up",
        "",
        f"Generated by `python scripts/bench_cache.py --hits {args.hits} --fresh {args.fresh}` on "
        f"{summary['measured_at']} ({summary['machine']}). Redis: {summary['redis']}.",
        "Time = click → result ready as the client sees it (POST /jobs + polling every 0.1 s), median of runs.",
        "",
        "| Conversion | Fresh (no-cache) | Cached | Speed-up |",
        "|---|---|---|---|",
    ]
    lines += [
        f"| {r['conversion']} | {r['fresh_median_s']} s | {r['cached_median_s']} s | {r['speedup_x']}× |" for r in rows
    ]
    (RESULTS / "cache_speedup.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
