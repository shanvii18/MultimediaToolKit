"""Keep-alive pinger: hour window, URL resolution and failure safety (D58)."""

from datetime import UTC, datetime

import pytest

from app.core.keepalive import KeepAlive, in_window, parse_hours, resolve_url


def test_parse_hours() -> None:
    assert parse_hours("2-19") == (2, 19)
    assert parse_hours("22-6") == (22, 6)
    assert parse_hours("") is None
    assert parse_hours("x-y") is None
    assert parse_hours("5-5") is None
    assert parse_hours("3-30") is None


@pytest.mark.parametrize(
    ("hour", "window", "expected"),
    [
        (2, (2, 19), True),
        (18, (2, 19), True),
        (19, (2, 19), False),
        (1, (2, 19), False),
        (23, (22, 6), True),
        (3, (22, 6), True),
        (12, (22, 6), False),
        (5, None, True),
    ],
)
def test_in_window(hour: int, window: tuple[int, int] | None, expected: bool) -> None:
    assert in_window(hour, window) is expected


def test_resolve_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("RENDER_EXTERNAL_URL", raising=False)
    assert resolve_url("") == ""
    assert resolve_url("https://api.example.com/") == "https://api.example.com/health"
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://svc.onrender.com")
    assert resolve_url("") == "https://svc.onrender.com/health"


def _at(hour: int) -> datetime:
    return datetime(2026, 12, 13, hour, 0, tzinfo=UTC)


def test_tick_pings_only_inside_window() -> None:
    sent: list[str] = []
    ka = KeepAlive("https://x/health", 600, (2, 19), ping=lambda u: sent.append(u) or 200, now=lambda: _at(10))
    assert ka.tick() is True
    ka._now = lambda: _at(20)
    assert ka.tick() is False
    assert sent == ["https://x/health"]


def test_tick_never_raises() -> None:
    def boom(_: str) -> int:
        raise OSError("network down")

    ka = KeepAlive("https://x/health", 600, None, ping=boom, now=lambda: _at(10))
    assert ka.tick() is True


def test_thread_starts_and_stops() -> None:
    ka = KeepAlive("https://x/health", 0.01, None, ping=lambda _u: 200)
    ka.start()
    ka.stop()
    assert ka._thread is not None and not ka._thread.is_alive()
