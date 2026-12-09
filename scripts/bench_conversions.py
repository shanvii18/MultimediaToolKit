"""Run EVERY conversion mode through the real API and record whether it works and how long it takes.

For each (conversion, mode) the server reports as available, the script uploads a small demo input
from demo-files/, queues the job, waits for it, and records:
  - api_ms       time for the POST /jobs request itself (what the user waits for after clicking)
  - process_s    job started -> finished on the worker (server clock)
  - total_s      click -> result ready, as the client sees it (queue wait + processing + polling)
  - first_s      total_s of the first run: includes loading a model into memory (cold start)
With --repeat N the warm figures are the median of runs 2..N (run 1 is the cold start).
Modes the server reports as not configured / coming soon are listed with their reason, not run.

    python scripts/bench_conversions.py --api http://localhost:8000
    python scripts/bench_conversions.py --api http://localhost:8000 --only text_to_image,image_to_text
    python scripts/bench_conversions.py --repeat 3          # median of 3 runs per mode (warm models)

Writes results/conversions.json and results/conversions.md (or results/<--name>.*). Standard library only.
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
DEMO = ROOT / "demo-files"
RESULTS = ROOT / "results"
TARGET_SECONDS = 5.0

# One small, realistic input per source format.
INPUT_FILE = {
    "audio": DEMO / "speech.wav",
    "video": DEMO / "talk.mp4",
    "image": DEMO / "sign.png",
    "animation": DEMO / "words.gif",
}
# Modes that need a different input than their source format's default.
INPUT_OVERRIDE = {("animation_to_audio", "soundtrack"): "video"}  # a clip *with* a sound track (MP4)
SAMPLE_TEXT = "Small steps every day build big results. Keep learning and keep shipping."


def parse_ts(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value.replace("Z", "+00:00")) if value else None


def run_job(api: str, token: str, conv: dict[str, Any], mode: str, asset_ids: dict[str, str], timeout: float) -> dict:
    """Queue one job, wait for it, return its timings and outcome."""
    params: dict[str, Any] = {"mode": mode}
    inputs: list[str] = []
    if conv["source"] == "text":
        params["text"] = SAMPLE_TEXT
    else:
        inputs = [asset_ids[INPUT_OVERRIDE.get((conv["id"], mode), conv["source"])]]
    t0 = time.perf_counter()
    status, job = json_request(
        "POST",
        f"{api}/api/v1/jobs",
        token,
        {"tool": conv["id"], "input_asset_ids": inputs, "params_json": params},
        headers={"Cache-Control": "no-cache"},  # measure real processing, never the result cache
    )
    api_ms = (time.perf_counter() - t0) * 1000
    if status != 200:
        return {"ok": False, "api_ms": round(api_ms, 1), "error": f"HTTP {status}: {job}"}
    deadline = time.monotonic() + timeout
    while job["status"] not in ("succeeded", "failed", "cancelled") and time.monotonic() < deadline:
        time.sleep(0.2)
        _, job = json_request("GET", f"{api}/api/v1/jobs/{job['id']}", token)
    total_s = time.perf_counter() - t0
    started, done = parse_ts(job.get("started_at")), parse_ts(job.get("completed_at"))
    result = {
        "ok": job["status"] == "succeeded",
        "status": job["status"],
        "api_ms": round(api_ms, 1),
        "process_s": (round((done - started).total_seconds(), 2) if started and done else None),
        "total_s": round(total_s, 2),
        "outputs": [o["asset"]["filename"] for o in job.get("outputs") or [] if o.get("asset")],
    }
    if not result["ok"]:
        result["error"] = f"{job.get('error_code')}: {(job.get('error_message') or '')[:200]}"
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Benchmark every conversion mode end to end.")
    parser.add_argument("--api", default="http://localhost:8000")
    parser.add_argument("--only", help="comma-separated conversion ids")
    parser.add_argument("--repeat", type=int, default=1, help="runs per mode; the median is reported")
    parser.add_argument("--timeout", type=float, default=600, help="max seconds per job")
    parser.add_argument("--name", default="conversions", help="results/<name>.json and .md (e.g. conversions_live)")
    args = parser.parse_args()
    api = args.api.rstrip("/")
    only = set(args.only.split(",")) if args.only else None

    status, catalogue = json_request("GET", f"{api}/api/v1/conversions")
    if status != 200:
        print(f"cannot read catalogue: HTTP {status}")
        return 1
    _, auth = json_request(
        "POST",
        f"{api}/api/v1/auth/signup",
        payload={"email": f"bench-{time.time_ns()}@example.com", "password": "bench-pass-9431"},
    )
    token = auth["token"]
    asset_ids: dict[str, str] = {}
    for kind, path in INPUT_FILE.items():
        body, ctype = multipart("file", path)
        st, raw, _ = request("POST", f"{api}/api/v1/media", token, body, ctype, timeout=120)
        if st != 200:
            print(f"upload {path.name} failed: HTTP {st}")
            return 1
        asset_ids[kind] = json.loads(raw)["id"]

    rows: list[dict[str, Any]] = []
    for conv in catalogue:
        if only and conv["id"] not in only:
            continue
        for mode in conv["modes"]:
            row: dict[str, Any] = {"conversion": conv["id"], "mode": mode["id"], "label": mode.get("label")}
            if mode.get("status") != "available":
                row.update(run=False, state=mode.get("status"), reason=(mode.get("reason") or "")[:160])
                rows.append(row)
                print(f"  --   {conv['id']:<20} {mode['id']:<15} {mode.get('status')}")
                continue
            runs = [run_job(api, token, conv, mode["id"], asset_ids, args.timeout) for _ in range(args.repeat)]
            ok_runs = [r for r in runs if r["ok"]]
            row.update(run=True, ok=len(ok_runs) == len(runs), runs=len(runs))
            if ok_runs:
                warm = ok_runs[1:] or ok_runs  # run 1 pays the model-load (cold start)
                row["first_s"] = ok_runs[0]["total_s"]
                row["api_ms"] = round(statistics.median(r["api_ms"] for r in warm), 1)
                row["process_s"] = round(statistics.median(r["process_s"] or 0 for r in warm), 2)
                row["total_s"] = round(statistics.median(r["total_s"] for r in warm), 2)
                row["within_target"] = row["total_s"] <= TARGET_SECONDS
                row["outputs"] = ok_runs[-1]["outputs"]
            failed = [r for r in runs if not r["ok"]]
            if failed:
                row["error"] = failed[0].get("error")
            rows.append(row)
            mark = "ok " if row["ok"] else "FAIL"
            print(
                f"  {mark} {conv['id']:<20} {mode['id']:<15} total {row.get('total_s', '-')!s:>7} s  {row.get('error', '')}"
            )

    ran = [r for r in rows if r["run"]]
    summary = {
        "measured_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "api": api,
        "machine": f"{platform.system()} {platform.release()}, {platform.processor() or platform.machine()}",
        "target_seconds": TARGET_SECONDS,
        "repeat": args.repeat,
        "name": args.name,
        "modes_total": len(rows),
        "modes_run": len(ran),
        "modes_ok": sum(1 for r in ran if r["ok"]),
        "modes_within_target": sum(1 for r in ran if r.get("within_target")),
        "max_api_ms": max((r["api_ms"] for r in ran if "api_ms" in r), default=None),
        "rows": rows,
    }
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / f"{args.name}.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    write_markdown(summary)
    print(
        f"\n{summary['modes_ok']}/{summary['modes_run']} modes succeeded, "
        f"{summary['modes_within_target']} finished within {TARGET_SECONDS:.0f} s; "
        f"slowest POST /jobs response {summary['max_api_ms']} ms"
    )
    return 0 if summary["modes_ok"] == summary["modes_run"] else 1


def write_markdown(s: dict[str, Any]) -> None:
    lines = [
        "# Conversion benchmark",
        "",
        f"Generated by `python scripts/bench_conversions.py --api {s['api']} --repeat {s['repeat']} "
        f"--name {s['name']}` "
        f"on {s['measured_at']} ({s['machine']}). Inputs: `demo-files/` (short clips).",
        "",
        f"**{s['modes_ok']}/{s['modes_run']} runnable modes succeeded; {s['modes_within_target']} finished "
        f"(click → result ready, warm) within {s['target_seconds']:.0f} s. Slowest `POST /jobs` API response: "
        f"{s['max_api_ms']} ms.**",
        "",
        "Warm = median of runs 2..N (models already loaded). First run = includes loading the model (cold start).",
        "",
        "| Conversion | Mode | Result | API response | Processing (warm) | Click → result (warm) | First run |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in s["rows"]:
        if not r["run"]:
            lines.append(f"| {r['conversion']} | {r['mode']} | not run: {r['state']} | | | | |")
            continue
        res = "✅" if r["ok"] else f"❌ {r.get('error', '')}"
        lines.append(
            f"| {r['conversion']} | {r['mode']} | {res} | {r.get('api_ms', '-')} ms | "
            f"{r.get('process_s', '-')} s | {r.get('total_s', '-')} s | {r.get('first_s', '-')} s |"
        )
    (RESULTS / f"{s['name']}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
