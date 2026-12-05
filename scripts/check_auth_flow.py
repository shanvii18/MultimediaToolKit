"""End-to-end check of the Phase 6 sign-in flow through the frontend's same-origin /api proxy.

Runs the flow a browser runs (cookie jar included) and times each auth endpoint:

  sign up -> /me with the JWT -> refresh (cookie + X-CSRF-Token) -> refresh without CSRF (403)
  -> reuse of a spent refresh token (session revoked) -> sign in -> forgot password -> reset with the
  emailed link -> old password rejected, new password accepted -> admin API refused for a normal user
  -> sign out (refresh cookie no longer works)

The reset link is read from Mailpit (``--mailpit http://localhost:8025``, what ``docker compose up`` runs)
or, without SMTP, from the API log where development prints it (``--api-log path``).

    python scripts/check_auth_flow.py --base http://localhost:3000 --mailpit http://localhost:8025

Writes results/auth_flow.json and results/auth_flow.md. Standard library only.
"""

from __future__ import annotations

import argparse
import http.cookiejar
import json
import platform
import re
import statistics
import sys
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"
# Throw-away accounts created by this check only.
PASSWORD = "flow-check-pass-31"  # noqa: S105
NEW_PASSWORD = "flow-check-new-pass-58"  # noqa: S105


class Browser:
    """urllib with its own cookie jar, like one browser profile."""

    def __init__(self, base: str) -> None:
        self.base = base.rstrip("/")
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def cookie(self, name: str) -> str | None:
        return next((c.value for c in self.jar if c.name == name), None)

    def call(
        self, method: str, path: str, body: dict | None = None, headers: dict | None = None
    ) -> tuple[int, Any, float]:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method)  # noqa: S310 - URL from the CLI flag
        if data is not None:
            req.add_header("Content-Type", "application/json")
        for k, v in (headers or {}).items():
            req.add_header(k, v)
        t0 = time.perf_counter()
        try:
            with self.opener.open(req, timeout=60) as res:
                raw, status = res.read(), res.status
        except urllib.error.HTTPError as err:
            raw, status = err.read(), err.code
        ms = (time.perf_counter() - t0) * 1000
        try:
            payload = json.loads(raw) if raw else None
        except ValueError:
            payload = raw.decode(errors="replace")
        return status, payload, ms

    def csrf(self) -> dict[str, str]:
        return {"X-CSRF-Token": self.cookie("mtk_csrf") or ""}


def reset_link(args: argparse.Namespace, email: str) -> str:
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        text = ""
        if args.mailpit:
            base = args.mailpit.rstrip("/")
            with urllib.request.urlopen(f"{base}/api/v1/search?query=to:{email}", timeout=10) as res:  # noqa: S310
                msgs = json.loads(res.read()).get("messages", [])
            if msgs:
                with urllib.request.urlopen(f"{base}/api/v1/message/{msgs[0]['ID']}", timeout=10) as res:  # noqa: S310
                    text = json.loads(res.read()).get("Text", "")
        elif args.api_log:
            text = Path(args.api_log).read_text(encoding="utf-8", errors="replace")
        links = re.findall(r"reset-password\?token=([\w-]+)", text)
        if links:
            return links[-1]
        time.sleep(0.5)
    raise RuntimeError("No reset link found (is Mailpit running, or is --api-log the API's log file?)")


def main() -> int:
    parser = argparse.ArgumentParser(description="End-to-end sign-in flow check through the frontend proxy.")
    parser.add_argument("--base", default="http://localhost:3000", help="frontend URL (its /api proxy is used)")
    parser.add_argument("--mailpit", default="", help="Mailpit URL, e.g. http://localhost:8025")
    parser.add_argument("--api-log", default="", help="API log file (development prints reset links without SMTP)")
    parser.add_argument("--runs", type=int, default=20, help="timed repetitions of /me and /refresh")
    args = parser.parse_args()
    if not (args.mailpit or args.api_log):
        parser.error("give --mailpit or --api-log so the reset link can be read")

    checks: list[tuple[str, bool]] = []
    timings: dict[str, list[float]] = {"signup": [], "login": [], "me": [], "refresh": [], "logout": []}

    def check(name: str, ok: bool) -> None:
        checks.append((name, ok))
        print(f"{'PASS' if ok else 'FAIL'}  {name}")

    b = Browser(args.base)
    email = f"flow-{time.time_ns()}@example.com"
    st, body, ms = b.call("POST", "/api/v1/auth/signup", {"email": email, "password": PASSWORD})
    timings["signup"].append(ms)
    check("sign-up returns 201 and a JWT access token", st == 201 and body["access_token"].count(".") == 2)
    check("refresh token is only in a cookie", b.cookie("mtk_refresh") is not None and "refresh" not in body)
    token = body["access_token"]

    for _ in range(args.runs):
        st, me, ms = b.call("GET", "/api/v1/me", headers={"Authorization": f"Bearer {token}"})
        timings["me"].append(ms)
    check("/me works with the access token through the proxy", st == 200 and me["email"] == email)

    for _ in range(args.runs):
        before = b.cookie("mtk_refresh")
        st, body, ms = b.call("POST", "/api/v1/auth/refresh", headers=b.csrf())
        timings["refresh"].append(ms)
        if st != 200 or b.cookie("mtk_refresh") == before:
            break
    check("refresh rotates the cookie every time", st == 200 and len(timings["refresh"]) == args.runs)
    token = body["access_token"]

    st, _, _ = b.call("POST", "/api/v1/auth/refresh", headers={})
    check("refresh without X-CSRF-Token is refused (403)", st == 403)

    spent = b.cookie("mtk_refresh")
    csrf = b.csrf()
    b.call("POST", "/api/v1/auth/refresh", headers=csrf)  # rotates: `spent` is now used
    time.sleep(11)  # past the two-tabs grace window
    thief = Browser(args.base)
    req_headers = {**csrf, "Cookie": f"mtk_refresh={spent}; mtk_csrf={csrf['X-CSRF-Token']}"}
    st, body, _ = thief.call("POST", "/api/v1/auth/refresh", headers=req_headers)
    reason = (body or {}).get("error", {}).get("reason") if isinstance(body, dict) else None
    check("reusing a spent refresh token is detected", st == 401 and reason == "refresh_reuse")
    st, _, _ = b.call("POST", "/api/v1/auth/refresh", headers=b.csrf())
    check("...and the whole session is revoked", st == 401)

    for _ in range(3):
        st, body, ms = b.call("POST", "/api/v1/auth/login", {"email": email, "password": PASSWORD})
        timings["login"].append(ms)
    check("sign-in works", st == 200)
    token = body["access_token"]

    st, _, _ = b.call("POST", "/api/v1/auth/password/forgot", {"email": email})
    check("forgot-password answers 202", st == 202)
    raw = reset_link(args, email)
    st, _, _ = b.call("POST", "/api/v1/auth/password/reset", {"token": raw, "password": NEW_PASSWORD})
    check("reset with the emailed link succeeds", st == 204)
    st, _, _ = b.call("GET", "/api/v1/me", headers={"Authorization": f"Bearer {token}"})
    check("reset signs out existing sessions at once", st == 401)
    st_old, _, _ = b.call("POST", "/api/v1/auth/login", {"email": email, "password": PASSWORD})
    st_new, body, _ = b.call("POST", "/api/v1/auth/login", {"email": email, "password": NEW_PASSWORD})
    check("old password refused, new password accepted", st_old == 401 and st_new == 200)
    token = body["access_token"]
    st, _, _ = b.call("POST", "/api/v1/auth/password/reset", {"token": raw, "password": "yet-another-pass-9"})
    check("reset link is single-use", st == 400)

    st, _, _ = b.call("GET", "/api/v1/admin/users", headers={"Authorization": f"Bearer {token}"})
    check("admin API refuses a normal user (403)", st == 403)

    st, _, ms = b.call("POST", "/api/v1/auth/logout", headers={"Authorization": f"Bearer {token}", **b.csrf()})
    timings["logout"].append(ms)
    st2, _, _ = b.call("GET", "/api/v1/me", headers={"Authorization": f"Bearer {token}"})
    check("sign-out ends the session immediately", st == 204 and st2 == 401 and b.cookie("mtk_refresh") is None)

    passed = sum(ok for _, ok in checks)
    rows = {
        name: {
            "median_ms": round(statistics.median(v), 1),
            "max_ms": round(max(v), 1),
            "n": len(v),
        }
        for name, v in timings.items()
        if v
    }
    summary = {
        "measured_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "base": args.base,
        "machine": f"{platform.system()} {platform.release()}, {platform.processor() or platform.machine()}",
        "checks_passed": passed,
        "checks_total": len(checks),
        "checks": [{"check": n, "passed": ok} for n, ok in checks],
        "latency_ms": rows,
    }
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "auth_flow.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    lines = [
        "# Sign-in flow check",
        "",
        f"Generated by `python scripts/check_auth_flow.py --runs {args.runs}` on {summary['measured_at']} "
        f"({summary['machine']}) against `{args.base}` (requests go through the frontend's /api proxy).",
        "",
        f"**{passed}/{len(checks)} checks passed.**",
        "",
        "| Check | Result |",
        "|---|---|",
        *[f"| {n} | {'✅' if ok else '❌'} |" for n, ok in checks],
        "",
        "| Endpoint | Median | Max | Requests |",
        "|---|---|---|---|",
        *[f"| {k} | {v['median_ms']} ms | {v['max_ms']} ms | {v['n']} |" for k, v in rows.items()],
        "",
        "Sign-up and sign-in include deliberate scrypt password hashing (memory-hard, ~16 MB per hash).",
    ]
    (RESULTS / "auth_flow.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
