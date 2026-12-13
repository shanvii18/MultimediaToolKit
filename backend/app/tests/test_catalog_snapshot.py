"""The frontend renders conversion pages from a saved catalogue before the API answers (D58).

Engine status may differ (it is refreshed live), but the shape must match the registry: if this fails,
run `npm run snapshot:conversions -- http://localhost:8000` in frontend/ after starting the API.
"""

import json
from pathlib import Path
from typing import Any

import pytest

from app.engines.registry import list_conversions

SNAPSHOT = Path(__file__).resolve().parents[3] / "frontend" / "src" / "data" / "conversions.snapshot.json"


def _shape(catalog: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        c["id"]: {
            "modes": sorted(m["id"] for m in c["modes"]),
            "params": sorted(p["name"] for p in c["params"]),
            "accepted": sorted(c["accepted_extensions"]),
        }
        for c in catalog
    }


@pytest.mark.skipif(not SNAPSHOT.exists(), reason="frontend not checked out next to the backend")
def test_frontend_snapshot_matches_registry() -> None:
    saved = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    assert _shape(saved) == _shape(list_conversions())
