"""Turn Locust's CSV output into results/load_test.json and results/load_test.md.

python loadtest/summarise.py --csv results/load --users 10 --duration 2m --workers "1 API process, embedded worker"
"""

from __future__ import annotations

import argparse
import csv
import json
import platform
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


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


def fmt(r: dict) -> str:
    return (
        f"| {r['type']} | {r['name']} | {r['requests']} | {r['failures']} | {r['median_ms']:.0f} ms "
        f"| {r['p95_ms']:.0f} ms | {r['max_ms']:.0f} ms |"
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv", default="results/load", help="the --csv prefix given to locust")
    parser.add_argument("--users", required=True)
    parser.add_argument("--duration", required=True)
    parser.add_argument("--workers", default="", help="how the server ran (recorded with the results)")
    args = parser.parse_args()

    # Guard against a run that was paused (laptop sleep) and therefore measured nothing meaningful.
    with open(ROOT / f"{args.csv}_stats_history.csv", newline="", encoding="utf-8") as fh:
        stamps = [int(r["Timestamp"]) for r in csv.DictReader(fh)]
    wall_seconds = max(stamps) - min(stamps)
    requested = parse_duration(args.duration)
    if wall_seconds > requested * 1.5 + 60:
        print(f"Run took {wall_seconds} s for a {requested} s test (machine asleep?). Not writing results; rerun.")
        return 1

    stats_path = ROOT / f"{args.csv}_stats.csv"
    rows = []
    with open(stats_path, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r["Name"] == "Aggregated":
                continue
            count = int(r["Request Count"])
            rows.append(
                {
                    "type": r["Type"],
                    "name": r["Name"],
                    "requests": count,
                    "failures": int(r["Failure Count"]),
                    "median_ms": float(r["Median Response Time"]),
                    "p95_ms": float(r["95%"]),
                    "p99_ms": float(r["99%"]),
                    "max_ms": float(r["Max Response Time"]),
                    "rps": round(float(r["Requests/s"]), 2),
                }
            )
    api = [r for r in rows if r["type"] != "JOB"]
    jobs = [r for r in rows if r["type"] == "JOB"]
    api_requests = sum(r["requests"] for r in api)
    summary = {
        "measured_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "machine": f"{platform.system()} {platform.release()}, {platform.processor() or platform.machine()}",
        "users": args.users,
        "duration": args.duration,
        "wall_seconds": wall_seconds,
        "server": args.workers,
        "api_requests": api_requests,
        "api_failures": sum(r["failures"] for r in api),
        "api_worst_p95_ms": max((r["p95_ms"] for r in api), default=0),
        "jobs_completed": sum(r["requests"] - r["failures"] for r in jobs),
        "jobs_failed": sum(r["failures"] for r in jobs),
        "jobs_per_minute": round(sum(r["rps"] for r in jobs) * 60, 1),
        "rows": rows,
    }
    (ROOT / "results" / "load_test.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    lines = [
        "# Load test (Locust)",
        "",
        f"`locust -f loadtest/locustfile.py --headless -u {args.users} -t {args.duration}` then "
        f"`python loadtest/summarise.py`, on {summary['measured_at']} ({summary['machine']}).",
        f"Server: {args.workers or 'see the command'}. Every job is sent with `Cache-Control: no-cache` (real processing).",
        "",
        f"**{summary['jobs_completed']} conversions completed, {summary['jobs_failed']} failed "
        f"({summary['jobs_per_minute']} jobs/min); {api_requests} API requests, {summary['api_failures']} failed; "
        f"worst API p95 {summary['api_worst_p95_ms']:.0f} ms.**",
        "",
        "| Type | Name | Count | Failed | Median | p95 | Max |",
        "|---|---|---|---|---|---|---|",
        *[fmt(r) for r in sorted(rows, key=lambda r: (r["type"] != "JOB", r["name"]))],
        "",
        "`JOB` rows are click → result ready (submit + polling every 0.5 s) under load, including queueing behind",
        "other users' jobs; the other rows are single HTTP requests.",
    ]
    (ROOT / "results" / "load_test.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
