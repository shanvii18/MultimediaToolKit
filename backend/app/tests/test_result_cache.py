"""Phase 5: Redis result cache (identical request -> earlier result reused, no re-processing)."""

import fakeredis
import pytest
from fastapi.testclient import TestClient

from app.core import config as config_module
from app.main import app
from app.services import result_cache

client = TestClient(app)
POSTER = {"tool": "text_to_image", "params_json": {"mode": "poster", "text": "Cache me if you can"}}


@pytest.fixture
def cache(monkeypatch):
    """Result cache switched on, backed by an in-memory Redis."""
    monkeypatch.setattr(config_module.settings, "RESULT_CACHE", True)
    result_cache.reset_for_tests()
    fake = fakeredis.FakeRedis()
    monkeypatch.setattr(result_cache, "_client", fake)
    yield fake
    result_cache.reset_for_tests()


def _submit(payload=POSTER, headers=None):
    res = client.post("/api/v1/jobs", json=payload, headers=headers or {})
    assert res.status_code == 200, res.text
    return res.json()


def _cache_count(outcome: str) -> float:
    return result_cache.CACHE_EVENTS.labels(outcome=outcome)._value.get()


def test_cache_key_is_deterministic_and_input_sensitive():
    key = result_cache.cache_key("u1", "image_to_text", {"mode": "ocr", "lang": "eng"}, ["abc"])
    assert key == result_cache.cache_key("u1", "image_to_text", {"lang": "eng", "mode": "ocr"}, ["abc"])
    assert key != result_cache.cache_key("u2", "image_to_text", {"mode": "ocr", "lang": "eng"}, ["abc"])
    assert key != result_cache.cache_key("u1", "image_to_text", {"mode": "ocr", "lang": "deu"}, ["abc"])
    assert key != result_cache.cache_key("u1", "image_to_text", {"mode": "ocr", "lang": "eng"}, ["abd"])
    assert result_cache.cache_key("u1", "image_to_text", {}, [None]) is None  # legacy asset without checksum


def test_identical_request_reuses_the_result(cache, worker):
    first = _submit()
    assert first["status"] == "queued" and first["cached_from"] is None
    worker.drain()
    done = client.get(f"/api/v1/jobs/{first['id']}").json()
    assert done["status"] == "succeeded"

    hits = _cache_count("hit")
    second = _submit()
    assert second["status"] == "succeeded"  # answered in the request itself, no worker involved
    assert second["cached_from"] == first["id"]
    assert [o["asset_id"] for o in second["outputs"]] == [o["asset_id"] for o in done["outputs"]]
    assert _cache_count("hit") == hits + 1


def test_different_options_are_a_miss(cache, worker):
    _submit()
    worker.drain()
    other = _submit({"tool": "text_to_image", "params_json": {"mode": "poster", "text": "Something else"}})
    assert other["status"] == "queued"


def test_no_cache_header_forces_a_fresh_conversion(cache, worker):
    _submit()
    worker.drain()
    fresh = _submit(headers={"Cache-Control": "no-cache"})
    assert fresh["status"] == "queued" and fresh["cached_from"] is None


def test_deleted_output_makes_the_entry_stale(cache, worker):
    first = _submit({"tool": "text_to_image", "params_json": {"mode": "poster", "text": "Delete my output"}})
    worker.drain()
    done = client.get(f"/api/v1/jobs/{first['id']}").json()
    assert client.delete(f"/api/v1/assets/{done['outputs'][0]['asset_id']}").status_code == 204

    again = _submit({"tool": "text_to_image", "params_json": {"mode": "poster", "text": "Delete my output"}})
    assert again["status"] == "queued"  # processed normally instead of pointing at a missing file
    key = result_cache.cache_key(again["user_id"], again["tool"], again["params_json"], [])
    assert cache.get(result_cache.KEY_PREFIX + key) is None  # the stale entry was dropped


def test_unreachable_redis_never_blocks_job_submission(monkeypatch):
    monkeypatch.setattr(config_module.settings, "RESULT_CACHE", True)
    monkeypatch.setattr(config_module.settings, "REDIS_URL", "redis://127.0.0.1:1/0")  # nothing listens here
    result_cache.reset_for_tests()
    try:
        unique = {"tool": "text_to_image", "params_json": {"mode": "poster", "text": "Redis is down"}}
        assert _submit(unique)["status"] == "queued"
        assert result_cache._redis() is None  # back-off: no reconnect attempt on every request
    finally:
        result_cache.reset_for_tests()


def test_cache_off_by_default():
    assert config_module.settings.result_cache_enabled is False
    assert _submit()["status"] == "queued"


def test_database_fallback_without_redis(monkeypatch, worker):
    """No Redis (Render Free): the jobs table answers an identical request instantly."""
    monkeypatch.setattr(config_module.settings, "RESULT_CACHE", True)
    monkeypatch.setattr(config_module.settings, "REDIS_URL", "redis://127.0.0.1:1/0")  # nothing listens here
    result_cache.reset_for_tests()
    payload = {"tool": "text_to_image", "params_json": {"mode": "poster", "text": "Database cache fallback"}}
    try:
        first = _submit(payload)
        assert first["status"] == "queued"
        worker.drain()
        second = _submit(payload)
        assert second["status"] == "succeeded" and second["cached_from"] == first["id"]
        fresh = _submit(payload, headers={"Cache-Control": "no-cache"})
        assert fresh["status"] == "queued"
    finally:
        result_cache.reset_for_tests()


def test_cache_on_by_default_in_production(monkeypatch):
    monkeypatch.setattr(config_module.settings, "RESULT_CACHE", None)
    monkeypatch.setattr(config_module.settings, "ENVIRONMENT", "production")
    assert config_module.settings.result_cache_enabled is True
    monkeypatch.setattr(config_module.settings, "RESULT_CACHE", False)
    assert config_module.settings.result_cache_enabled is False
