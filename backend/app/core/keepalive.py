"""Keep a free-tier host awake during the hours people use the site (see docs/DECISIONS.md D58).

Render Free stops a service after 15 minutes without inbound HTTP traffic; the next visitor then waits
for a cold start (container boot + Python imports + database migration check on 0.1 CPU). A GitHub
Actions cron was meant to ping every 10 minutes, but GitHub drops most scheduled runs on busy runners:
on 10-12 Dec 2026 only 2-4 of the ~100 daily pings actually ran, so the API slept most of the day.

This thread pings the service's own *public* URL, so the request goes through Render's proxy and counts
as inbound traffic. Once anything wakes the service (a visitor or a surviving cron ping), it stays warm
until the active window ends, then is allowed to sleep, which keeps it inside the free instance-hours.
"""

from __future__ import annotations

import logging
import os
import threading
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime

logger = logging.getLogger(__name__)


def parse_hours(spec: str) -> tuple[int, int] | None:
    """Parse "START-END" (UTC hours, END exclusive, may wrap past midnight). Empty or bad -> None (always)."""
    try:
        start_s, end_s = spec.split("-", 1)
        start, end = int(start_s), int(end_s)
    except ValueError:
        return None
    if not (0 <= start <= 23 and 0 <= end <= 24) or start == end:
        return None
    return start, end


def in_window(hour: int, window: tuple[int, int] | None) -> bool:
    """True when ``hour`` (UTC, 0-23) is inside the window; no window means always."""
    if window is None:
        return True
    start, end = window
    return start <= hour < end if start < end else hour >= start or hour < end


def resolve_url(configured: str) -> str:
    """The URL to ping: KEEPALIVE_URL, else Render's own RENDER_EXTERNAL_URL; '' disables keep-alive."""
    base = (configured or os.environ.get("RENDER_EXTERNAL_URL", "")).strip().rstrip("/")
    return f"{base}/health" if base else ""


def _ping(url: str) -> int:
    if not url.startswith(("https://", "http://")):
        raise ValueError(f"keep-alive URL must be http(s): {url!r}")
    req = urllib.request.Request(url, headers={"User-Agent": "mtk-keepalive/1"})  # noqa: S310 - scheme checked
    with urllib.request.urlopen(req, timeout=30) as res:  # noqa: S310 - scheme checked above
        return int(res.status)


class KeepAlive:
    """Background thread that pings ``url`` every ``interval`` seconds while inside the UTC hour window."""

    def __init__(
        self,
        url: str,
        interval: float,
        window: tuple[int, int] | None,
        ping: Callable[[str], int] = _ping,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.url = url
        self.interval = interval
        self.window = window
        self._ping = ping
        self._now = now
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def tick(self) -> bool:
        """One step: ping if inside the window. Returns True when a ping was sent. Never raises."""
        if not in_window(self._now().hour, self.window):
            return False
        try:
            status = self._ping(self.url)
            logger.debug("keep-alive ping %s -> %s", self.url, status)
        except Exception as exc:  # noqa: BLE001 - a failed ping must never hurt the API
            logger.warning("keep-alive ping failed: %s", exc)
        return True

    def _run(self) -> None:
        while not self._stop.wait(self.interval):
            self.tick()

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="keepalive", daemon=True)
        self._thread.start()
        logger.info("keep-alive on: %s every %ss, UTC hours %s", self.url, self.interval, self.window or "all")

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)
