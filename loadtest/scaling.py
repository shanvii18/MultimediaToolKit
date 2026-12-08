"""Horizontal-scaling experiment: job throughput with 1, 2, 3 and 4 workers.

Runs against the Docker Compose stack. For every worker count it scales the `worker` service, waits until the job
queue is empty, runs the same Locust load (loadtest/locustfile.py) and records completed jobs per minute and
click -> result latency. Writes results/scaling.json and results/scaling.md.

    $env:SIGNUP_RATE_LIMIT_PER_HOUR = "100000"     # every simulated user signs up
    backend\\.venv\\Scripts\\python.exe loadtest\\scaling.py --workers 1 2 3 4 --users 30 --duration 2m

Every run uses the same users, think time and conversions, so the only variable is the number of workers.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import platform
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "results" / "scaling"
HOST = "http://localhost:8000"


def parse_duration(text: str) -> int:
    """Locust's -t value (90s, 2m, 1h30m) in seconds."""
    total, number = 0, ""
    for ch in text:
        if ch.isdigit():
            number += ch
        else:
            total += int(number) * {"s": 1, "m": 60, "h": 3600}[ch]
            number = ""
    return total + int(number or 0)


def compose(*args: str) -> str:
    done = subprocess.run(
        ["docker", "compose", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=True
    )
    return done.stdout


def running_workers() -> int:
    return len([line for line in compose("ps", "worker", "-q", "--status", "running").splitlines() if line.strip()])


def unfinished_jobs() -> int:
    out = compose(
        "exec", "-T", "postgres", "psql", "-U", os.environ.get("POSTGRES_USER", "postgres"),
        "-d", os.environ.get("POSTGRES_DB", "multimediatoolkit"), "-tAc",
        "SELECT count(*) FROM jobs WHERE status IN ('queued', 'running')",
    )
    return int(out.strip() or 0)


def scale_to(workers: int) -> None:
    compose("up", "-d", "--wait", "backend")  # picks up SIGNUP_RATE_LIMIT_PER_HOUR
    compose("up", "-d", "--no-recreate", "--scale", f"worker={workers}", "worker")
    deadline = time.monotonic() + 120
    while running_workers() != workers:
        if time.monotonic() > deadline:
            raise RuntimeError(f"expected {workers} running workers, found {running_workers()}")
        time.sleep(2)
    time.sleep(10)  # let new worker processes import their engines and start polling


def wait_for_empty_queue() -> None:
    deadline = time.monotonic() + 300
    while (left := unfinished_jobs()) > 0:
        if time.monotonic() > deadline:
            raise RuntimeError(f"{left} jobs still queued/running after 5 minutes")
        time.sleep(3)


def run_locust(prefix: Path, users: int, duration: str) -> None:
    subprocess.run(
        [
            sys.executable, "-m", "locust", "-f", str(ROOT / "loadtest" / "locustfile.py"), "--host", HOST,
            "--headless", "-u", str(users), "-r", "2", "-t", duration,
            "--csv", str(prefix), "--only-summary",
        ],
        cwd=ROOT, check=False,  # locust exits 1 when any request failed; failures are counted from the CSV
    )


def summarise(prefix: Path, requested_seconds: int, workers: int, users: int) -> dict:
    with open(f"{prefix}_stats_history.csv", newline="", encoding="utf-8") as fh:
        stamps = [int(r["Timestamp"]) for r in csv.DictReader(fh)]
    wall = max(stamps) - min(stamps)
    if wall > requested_seconds * 1.5 + 60:
        raise RuntimeError(f"run with {workers} workers took {wall} s for {requested_seconds} s (machine asleep?)")

    conversions, api_requests, api_failures, submit_p95, signups = [], 0, 0, 0.0, 0
    with open(f"{prefix}_stats.csv", newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r["Name"] == "Aggregated":
                continue
            if r["Type"] == "JOB":
                conversions.append(
                    {
                        "name": r["Name"],
                        "jobs": int(r["Request Count"]),
                        "failed": int(r["Failure Count"]),
                        "median_ms": float(r["Median Response Time"]),
                        "p95_ms": float(r["95%"]),
                    }
                )
            else:
                api_requests += int(r["Request Count"])
                api_failures += int(r["Failure Count"])
                if r["Name"] == "auth: signup":
                    signups = int(r["Request Count"]) - int(r["Failure Count"])
                if r["Name"] == "jobs: submit":
                    submit_p95 = float(r["95%"])
    if signups < users:
        raise RuntimeError(f"only {signups}/{users} users signed up with {workers} workers; the load was not equal")
    completed = sum(c["jobs"] - c["failed"] for c in conversions)
    return {
        "workers": workers,
        "wall_seconds": wall,
        "jobs_completed": completed,
        "jobs_failed": sum(c["failed"] for c in conversions),
        "jobs_per_minute": round(completed / wall * 60, 1),
        "job_median_ms_worst": max(c["median_ms"] for c in conversions),
        "job_p95_ms_worst": max(c["p95_ms"] for c in conversions),
        "submit_p95_ms": submit_p95,
        "api_requests": api_requests,
        "api_failures": api_failures,
        "users_signed_up": signups,
        "conversions": conversions,
    }


def write_report(runs: list[dict], users: int, duration: str) -> None:
    base = runs[0]["jobs_per_minute"]
    for r in runs:
        r["speedup"] = round(r["jobs_per_minute"] / base, 2)
        r["efficiency"] = round(r["speedup"] / (r["workers"] / runs[0]["workers"]), 2)
    best = max(runs, key=lambda r: r["jobs_per_minute"])
    per_worker = best["jobs_per_minute"] / best["workers"]
    summary = {
        "measured_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "machine": f"{platform.system()} {platform.release()}, {platform.processor() or platform.machine()}, "
        f"{os.cpu_count()} logical CPUs",
        "setup": f"Docker Compose stack, {users} Locust users (all signed up in every run), {duration} per run, "
        "think time 1-3 s, "
        "3 light conversions (audio extract, OCR, poster), result cache bypassed",
        "runs": runs,
        "jobs_per_minute_per_worker": round(per_worker, 1),
    }
    (ROOT / "results" / "scaling.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")

    lines = [
        "# Horizontal scaling: workers vs throughput",
        "",
        f"`python loadtest/scaling.py --users {users} --duration {duration}` on {summary['measured_at']} "
        f"({summary['machine']}).",
        "",
        f"Setup: {summary['setup']}. Only the number of `worker` replicas changes between runs "
        "(`docker compose up -d --scale worker=N`).",
        "",
        "| Workers | Jobs done | Failed | Jobs/min | Speed-up | Efficiency | Job median (worst conversion) "
        "| Job p95 (worst conversion) | `POST /jobs` p95 | API requests (failed) |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in runs:
        lines.append(
            f"| {r['workers']} | {r['jobs_completed']} | {r['jobs_failed']} | **{r['jobs_per_minute']}** "
            f"| {r['speedup']}x | {r['efficiency']:.0%} | {r['job_median_ms_worst'] / 1000:.1f} s "
            f"| {r['job_p95_ms_worst'] / 1000:.1f} s | {r['submit_p95_ms']:.0f} ms "
            f"| {r['api_requests']} ({r['api_failures']}) |"
        )
    lines += [
        "",
        "Speed-up = jobs/min relative to 1 worker; efficiency = speed-up / workers (100% = perfectly linear).",
        "",
        "## Capacity estimate",
        "",
        f"At the best run, one worker completes about **{per_worker:.1f} light jobs/min** on this laptop. "
        "Workers needed for a target load, assuming the same job mix and near-linear scaling:",
        "",
        "| Target | Workers needed |",
        "|---|---|",
    ]
    for target in (100, 1_000, 10_000):
        lines.append(f"| {target:,} jobs/min | {math.ceil(target / per_worker)} |")
    lines += [
        "",
        "This is an extrapolation, not a measurement: past a few dozen workers the shared PostgreSQL queue, storage "
        "and the API would need checking, and heavy jobs (Whisper, TTS) take much longer than these light ones.",
        "",
    ]
    (ROOT / "results" / "scaling.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, nargs="+", default=[1, 2, 3, 4])
    parser.add_argument("--users", type=int, default=30)
    parser.add_argument("--duration", default="2m")
    args = parser.parse_args()
    if int(os.environ.get("SIGNUP_RATE_LIMIT_PER_HOUR", "0")) < args.users * len(args.workers):
        print("Set SIGNUP_RATE_LIMIT_PER_HOUR high (e.g. 100000): every simulated user signs up.")
        return 2

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    runs = []
    for n in args.workers:
        print(f"--- {n} worker(s) ---", flush=True)
        scale_to(n)
        wait_for_empty_queue()
        prefix = OUT_DIR / f"w{n}"
        run_locust(prefix, args.users, args.duration)
        run = summarise(prefix, parse_duration(args.duration), n, args.users)
        print(f"{n} worker(s): {run['jobs_per_minute']} jobs/min, p95 {run['job_p95_ms_worst'] / 1000:.1f} s",
              flush=True)
        runs.append(run)
        wait_for_empty_queue()
    write_report(runs, args.users, args.duration)
    scale_to(1)
    print((ROOT / "results" / "scaling.md").read_text(encoding="utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
