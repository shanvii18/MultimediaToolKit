"""Time helpers.

All timestamps in the database are naive UTC (``TIMESTAMP WITHOUT TIME ZONE``, migration 0001).
``datetime.utcnow()`` is deprecated since Python 3.12, so every module uses :func:`utcnow` instead.
"""

from datetime import UTC, datetime


def utcnow() -> datetime:
    """Return the current UTC time as a naive datetime (matches how values are stored)."""
    return datetime.now(UTC).replace(tzinfo=None)
