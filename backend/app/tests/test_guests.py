"""Guest conversions and visitor counts (D59): limits, privacy between guests, clean-up, sign-up keeps work."""

import io
import uuid
import wave
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.adapters.ffmpeg_adapter import ffmpeg_adapter
from app.api.v1.auth import limiter
from app.core import config as config_module
from app.core.database import SessionLocal
from app.main import app
from app.models.entities import Asset, Job, User, Visitor
from app.services import guests

client = TestClient(app)
settings = config_module.settings
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
PASSWORD = "correct horse battery"
BROWSER = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36"


@pytest.fixture(autouse=True)
def production_like_auth(monkeypatch):
    monkeypatch.setattr(settings, "AUTH_MODE", "access_key")
    limiter.reset()
    client.cookies.clear()
    # Each test is its own network, so the per-IP guest limit of one test never leaks into another.
    client.headers["X-Forwarded-For"] = f"198.18.{uuid.uuid4().int % 250}.{uuid.uuid4().int % 250 + 1}, 10.0.0.1"
    client.headers["User-Agent"] = BROWSER
    yield
    limiter.reset()


def start_guest(visitor_id: str | None = None) -> dict:
    res = client.post("/api/v1/auth/guest", json={"visitor_id": visitor_id})
    assert res.status_code == 201, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def poster(headers: dict, text: str = "Hello", mode: str = "poster"):
    body = {"tool": "text_to_image", "input_asset_ids": [], "params_json": {"mode": mode, "text": text}}
    return client.post("/api/v1/jobs", json=body, headers=headers)


def reason(res) -> str:
    return res.json()["error"].get("reason", "")


def upload(headers: dict, data: bytes, name: str):
    return client.post(
        "/api/v1/media", files={"file": (name, io.BytesIO(data), "application/octet-stream")}, headers=headers
    )


def wav(seconds: float) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(b"\x00\x00" * int(8000 * seconds))
    return buf.getvalue()


def test_guest_session_is_a_private_guest_account():
    headers = start_guest()
    me = client.get("/api/v1/me", headers=headers).json()
    assert me["role"] == "guest" and me["email"] == ""
    assert me["guest"] == {"used": 0, "limit": settings.GUEST_MAX_CONVERSIONS}


def test_guest_gets_three_conversions_then_must_sign_up():
    headers = start_guest()
    for i in range(settings.GUEST_MAX_CONVERSIONS):
        assert poster(headers, f"Hello {i}").status_code == 200
    res = poster(headers, "one more")
    assert res.status_code == 403 and reason(res) == "guest_limit"
    assert "Sign up" in res.json()["detail"]
    assert client.get("/api/v1/me", headers=headers).json()["guest"]["used"] == 3


def test_guest_limit_per_ip_across_guest_accounts(monkeypatch):
    monkeypatch.setattr(settings, "GUEST_IP_DAILY_LIMIT", 2)
    first, second = start_guest(), start_guest()
    assert poster(first, "a").status_code == 200
    assert poster(first, "b").status_code == 200
    res = poster(second, "c")  # a fresh guest on the same network (e.g. after clearing cookies)
    assert res.status_code == 403 and reason(res) == "guest_limit"


def test_guest_cannot_use_video_tools_or_ai_modes():
    headers = start_guest()
    res = upload(headers, b"\x00" * 64, "clip.mp4")
    assert res.status_code == 403 and reason(res) == "guest_video"
    res = client.post(
        "/api/v1/jobs", json={"tool": "text_to_video", "params_json": {"mode": "slides", "text": "Hi"}}, headers=headers
    )
    assert res.status_code == 403 and reason(res) == "guest_video"
    res = poster(headers, "a red apple", mode="ai")
    assert res.status_code == 403 and reason(res) == "guest_ai"
    assert client.get("/api/v1/me", headers=headers).json()["guest"]["used"] == 0  # refusals do not count


def test_guest_file_size_limit(monkeypatch):
    monkeypatch.setattr(settings, "GUEST_MAX_UPLOAD_BYTES", 32)
    res = upload(start_guest(), PNG, "big.png")
    assert res.status_code == 413 and reason(res) == "guest_file_too_large"


@pytest.mark.skipif(not ffmpeg_adapter.is_available(), reason="FFmpeg not installed")
def test_guest_audio_length_limit(monkeypatch):
    monkeypatch.setattr(settings, "GUEST_MAX_MEDIA_SECONDS", 1)
    headers = start_guest()
    asset = upload(headers, wav(3), "long.wav").json()
    body = {"tool": "audio_to_image", "input_asset_ids": [asset["id"]], "params_json": {"mode": "waveform"}}
    res = client.post("/api/v1/jobs", json=body, headers=headers)
    assert res.status_code == 403 and reason(res) == "guest_media_too_long"


def test_guests_cannot_see_each_others_files_or_jobs():
    alice, bob = start_guest(), start_guest()
    asset = upload(alice, PNG, "alice.png").json()
    job = poster(alice, "alice's secret").json()
    assert client.get(f"/api/v1/assets/{asset['id']}", headers=bob).status_code == 404
    assert client.get(f"/api/v1/assets/{asset['id']}/download", headers=bob).status_code in (403, 404)
    assert client.get(f"/api/v1/jobs/{job['id']}", headers=bob).status_code == 404
    assert client.get("/api/v1/assets", headers=bob).json() == []
    assert client.get("/api/v1/jobs", headers=bob).json() == []
    body = {"tool": "image_to_text", "input_asset_ids": [asset["id"]], "params_json": {}}
    assert client.post("/api/v1/jobs", json=body, headers=bob).status_code == 404
    assert [j["id"] for j in client.get("/api/v1/jobs", headers=alice).json()] == [job["id"]]


def test_guest_cannot_create_projects():
    res = client.post("/api/v1/projects", json={"title": "Mine"}, headers=start_guest())
    assert res.status_code == 403 and reason(res) == "guest_account_needed"


def test_sign_up_from_a_guest_session_keeps_the_same_account_and_its_jobs():
    headers = start_guest()
    guest_id = client.get("/api/v1/me", headers=headers).json()["id"]
    job = poster(headers).json()
    addr = f"guest-up-{uuid.uuid4().hex[:8]}@example.com"
    res = client.post("/api/v1/auth/signup", json={"email": addr, "password": PASSWORD}, headers=headers)
    assert res.status_code == 201, res.text
    assert res.json()["user"]["id"] == guest_id and res.json()["user"]["role"] == "user"
    new = {"Authorization": f"Bearer {res.json()['access_token']}"}
    assert [j["id"] for j in client.get("/api/v1/jobs", headers=new).json()] == [job["id"]]
    assert client.get("/api/v1/me", headers=headers).status_code == 401  # the guest session ended
    for i in range(settings.GUEST_MAX_CONVERSIONS + 1):  # no guest limit any more
        assert poster(new, f"after {i}").status_code == 200


def test_sign_in_from_a_guest_session_moves_the_guest_jobs():
    addr = f"guest-in-{uuid.uuid4().hex[:8]}@example.com"
    assert client.post("/api/v1/auth/signup", json={"email": addr, "password": PASSWORD}).status_code == 201
    client.cookies.clear()
    headers = start_guest()
    job = poster(headers).json()
    res = client.post("/api/v1/auth/login", json={"email": addr, "password": PASSWORD}, headers=headers)
    assert res.status_code == 200, res.text
    mine = {"Authorization": f"Bearer {res.json()['access_token']}"}
    assert job["id"] in [j["id"] for j in client.get("/api/v1/jobs", headers=mine).json()]


def test_guest_files_are_deleted_after_24_hours_but_the_limit_still_holds():
    headers = start_guest()
    asset = upload(headers, PNG, "old.png").json()
    job = poster(headers, "typed text").json()
    with SessionLocal() as db:
        old = guests.utcnow() - timedelta(hours=settings.GUEST_RETENTION_HOURS + 1)
        db.query(Asset).filter(Asset.id == asset["id"]).update({Asset.created_at: old})
        db.query(Job).filter(Job.id == job["id"]).update({Job.created_at: old, Job.status: "succeeded"})
        db.commit()
        assert guests.purge_expired(db) >= 1
        assert db.get(Asset, asset["id"]) is None
        kept = db.get(Job, job["id"])
        assert kept is not None and kept.params_json == {}
    assert client.get("/api/v1/me", headers=headers).json()["guest"]["used"] == 1


def test_purge_leaves_signed_up_users_alone():
    addr = f"keep-{uuid.uuid4().hex[:8]}@example.com"
    token = client.post("/api/v1/auth/signup", json={"email": addr, "password": PASSWORD}).json()["access_token"]
    asset = upload({"Authorization": f"Bearer {token}"}, PNG, "mine.png").json()
    with SessionLocal() as db:
        db.query(Asset).filter(Asset.id == asset["id"]).update({Asset.created_at: guests.utcnow() - timedelta(days=30)})
        db.commit()
        guests.purge_expired(db)
        assert db.get(Asset, asset["id"]) is not None


def test_visits_are_counted_per_browser_and_bots_are_ignored():
    vid = str(uuid.uuid4())
    assert client.post("/api/v1/visits", json={"visitor_id": vid}, headers={"User-Agent": BROWSER}).status_code == 204
    client.post("/api/v1/visits", json={"visitor_id": vid}, headers={"User-Agent": BROWSER})
    bot = str(uuid.uuid4())
    client.post("/api/v1/visits", json={"visitor_id": bot}, headers={"User-Agent": "LinkedInBot/1.0"})
    client.post("/api/v1/visits", json={"visitor_id": "not-a-uuid"}, headers={"User-Agent": BROWSER})
    with SessionLocal() as db:
        visitor = db.get(Visitor, vid)
        assert visitor is not None and visitor.visits == 2 and visitor.ip_hash and visitor.ip_hash != "testclient"
        assert db.get(Visitor, bot) is None


def test_guest_and_visitor_are_linked_and_counted_for_the_admin():
    vid = str(uuid.uuid4())
    client.post("/api/v1/visits", json={"visitor_id": vid}, headers={"User-Agent": BROWSER})
    headers = start_guest(vid)
    poster(headers)
    with SessionLocal() as db:
        guest_id = client.get("/api/v1/me", headers=headers).json()["id"]
        assert db.get(Visitor, vid).user_id == guest_id
        admin_email = f"admin-{uuid.uuid4().hex[:8]}@example.com"
    res = client.post("/api/v1/auth/signup", json={"email": admin_email, "password": PASSWORD})
    with SessionLocal() as db:
        db.query(User).filter(User.email == admin_email).update({User.role: "admin"})
        db.commit()
    stats = client.get("/api/v1/admin/stats", headers={"Authorization": f"Bearer {res.json()['access_token']}"}).json()
    assert stats["visitors_total"] >= 1 and stats["guest_accounts"] >= 1 and stats["people_who_converted"] >= 1
    assert stats["users"] >= 1
