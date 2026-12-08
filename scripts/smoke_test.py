"""End-to-end smoke test against a running MultimediaToolKit API (local, Docker or deployed).

Flow: health -> sign up a throwaway account -> upload demo-files/talk.mp4 -> queue a
video_to_audio job -> poll until it finishes -> download the MP3 -> sign out.

Standard library only, so it runs anywhere Python 3.11+ is installed:

    python scripts/smoke_test.py                              # http://localhost:8000
    python scripts/smoke_test.py --api https://mtk-backend.onrender.com --timeout 300
    python scripts/smoke_test.py --out results/smoke_test.json

Exit code 0 = every step passed. With --out, step timings are saved as JSON (so the numbers
in the README can be re-measured by anyone).
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import platform
import secrets
import sys
import time
import urllib.error
import urllib.request
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DEMO_VIDEO = ROOT / "demo-files" / "talk.mp4"


class SmokeError(RuntimeError):
    """A step of the smoke test failed."""


def request(
    method: str,
    url: str,
    token: str | None = None,
    body: bytes | None = None,
    content_type: str | None = None,
    timeout: float = 60,
    headers: dict[str, str] | None = None,
) -> tuple[int, bytes, dict[str, str]]:
    """Send one HTTP request; return (status, body, headers). HTTP errors are returned, not raised.

    Header names are lower-cased: HTTP header names are case-insensitive.
    """
    req = urllib.request.Request(url, data=body, method=method)  # noqa: S310 - URL comes from the CLI flag
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    if content_type:
        req.add_header("Content-Type", content_type)
    for name, value in (headers or {}).items():
        req.add_header(name, value)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:  # noqa: S310
            return (res.status, res.read(), {k.lower(): v for k, v in res.headers.items()})
    except urllib.error.HTTPError as err:
        return err.code, err.read(), {k.lower(): v for k, v in err.headers.items()}


def json_request(
    method: str, url: str, token: str | None = None, payload: Any = None, headers: dict[str, str] | None = None
) -> tuple[int, Any]:
    """JSON in, JSON out."""
    body = json.dumps(payload).encode() if payload is not None else None
    status, raw, _ = request(method, url, token, body, "application/json" if body else None, headers=headers)
    try:
        return status, json.loads(raw) if raw else None
    except json.JSONDecodeError:
        return status, raw.decode(errors="replace")


def multipart(field: str, path: Path) -> tuple[bytes, str]:
    """Encode one file as multipart/form-data (what a browser <input type=file> sends)."""
    boundary = uuid.uuid4().hex
    mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    head = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="{field}"; filename="{path.name}"\r\n'
        f"Content-Type: {mime}\r\n\r\n"
    ).encode()
    return (head + path.read_bytes() + f"\r\n--{boundary}--\r\n".encode(), f"multipart/form-data; boundary={boundary}")


def run(api: str, timeout: float) -> dict[str, Any]:
    """Execute every step and return timings. Raises SmokeError on the first failure."""
    api = api.rstrip("/")
    timings: dict[str, float] = {}

    def step(name: str, started: float) -> None:
        timings[name] = round(time.perf_counter() - started, 3)
        print(f"  ok  {name:<10} {timings[name]:>7.3f} s")

    t = time.perf_counter()
    deadline = time.monotonic() + timeout
    while True:  # free-tier hosts may be asleep: keep trying until the deadline
        try:
            status, _, _ = request("GET", f"{api}/health", timeout=30)
            if status == 200:
                break
        except OSError:
            pass
        if time.monotonic() > deadline:
            raise SmokeError(f"/health did not return 200 within {timeout:.0f} s")
        time.sleep(3)
    step("health", t)

    t = time.perf_counter()
    email = f"smoke-{secrets.token_hex(6)}@example.com"
    status, data = json_request(
        "POST", f"{api}/api/v1/auth/signup", payload={"email": email, "password": secrets.token_urlsafe(16)}
    )
    if status != 201:
        raise SmokeError(f"signup returned {status}: {data}")
    token = data["token"]
    step("signup", t)

    t = time.perf_counter()
    body, ctype = multipart("file", DEMO_VIDEO)
    status, raw, _ = request("POST", f"{api}/api/v1/media", token, body, ctype, timeout=120)
    if status != 200:
        raise SmokeError(f"upload returned {status}: {raw[:300]!r}")
    asset_id = json.loads(raw)["id"]
    step("upload", t)

    t = time.perf_counter()
    status, job = json_request(
        "POST",
        f"{api}/api/v1/jobs",
        token,
        {"tool": "video_to_audio", "input_asset_ids": [asset_id], "params_json": {"audio_format": "mp3"}},
    )
    if status != 200:
        raise SmokeError(f"create job returned {status}: {job}")
    while job["status"] not in ("succeeded", "failed", "cancelled"):
        if time.monotonic() > deadline + timeout:
            raise SmokeError(f"job {job['id']} still '{job['status']}' after waiting")
        time.sleep(0.5)
        status, job = json_request("GET", f"{api}/api/v1/jobs/{job['id']}", token)
    if job["status"] != "succeeded":
        raise SmokeError(f"job failed: {job.get('error_code')} {job.get('error_message')}")
    step("convert", t)

    t = time.perf_counter()
    output = job["outputs"][0]["asset"]
    status, audio, headers = request("GET", f"{api}{output['download_url']}", timeout=120)
    if status != 200 or len(audio) < 1000:
        raise SmokeError(f"download returned {status} with {len(audio)} bytes")
    # Local storage: the API serves the file with nosniff. S3 storage: the API redirects to a presigned URL whose
    # response is forced to download (Content-Disposition: attachment); buckets do not send nosniff.
    forced_download = headers.get("content-disposition", "").lower().startswith("attachment")
    if headers.get("x-content-type-options") != "nosniff" and not forced_download:
        raise SmokeError("download is neither nosniff nor forced to download (could render in the browser)")
    step("download", t)

    request("POST", f"{api}/api/v1/auth/logout", token)
    return {"timings_seconds": timings, "output_bytes": len(audio), "output_type": output["media_type"]}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--api", default="http://localhost:8000", help="API base URL")
    parser.add_argument("--timeout", type=float, default=180, help="seconds to wait for /health and for the job")
    parser.add_argument("--out", help="save timings as JSON, e.g. results/smoke_test.json")
    args = parser.parse_args()

    print(f"Smoke test against {args.api}")
    try:
        result = run(args.api, args.timeout)
    except SmokeError as err:
        print(f"  FAIL {err}")
        return 1
    print("PASS")
    if args.out:
        record = {
            "measured_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "api": args.api,
            "client": f"{platform.system()} {platform.release()}, Python {platform.python_version()}",
            "input": "demo-files/talk.mp4 (video_to_audio, mp3)",
            **result,
        }
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
        print(f"saved {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
