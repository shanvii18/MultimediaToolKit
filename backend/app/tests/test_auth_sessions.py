"""Phase 6: JWT access tokens, rotating refresh tokens (httpOnly cookie + CSRF), password reset, admin role."""

from __future__ import annotations

import re
import time
import uuid
from datetime import timedelta

import jwt
import pytest
from fastapi.testclient import TestClient

from app.api.v1.auth import limiter
from app.core import config as config_module
from app.core.clock import utcnow
from app.core.database import SessionLocal
from app.core.security import create_access_key
from app.main import app
from app.models.entities import AuthSession, PasswordResetToken, RefreshToken, User
from app.services import auth_sessions, mailer

settings = config_module.settings
PASSWORD = "correct horse battery"


@pytest.fixture(autouse=True)
def production_like_auth(monkeypatch):
    monkeypatch.setattr(settings, "AUTH_MODE", "access_key")
    limiter.reset()
    yield
    limiter.reset()


@pytest.fixture
def outbox(monkeypatch):
    box: list = []
    monkeypatch.setattr(mailer, "OUTBOX", box)
    return box


def new_client() -> TestClient:
    """Each browser gets its own cookie jar."""
    return TestClient(app)


def email() -> str:
    return f"s-{uuid.uuid4().hex[:10]}@example.com"


def sign_up(c: TestClient, addr: str | None = None) -> dict:
    r = c.post("/api/v1/auth/signup", json={"email": addr or email(), "password": PASSWORD})
    assert r.status_code == 201, r.text
    return r.json()


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def csrf(c: TestClient) -> dict:
    return {"X-CSRF-Token": c.cookies.get("mtk_csrf") or ""}


def refresh(c: TestClient, headers: dict | None = None):
    return c.post("/api/v1/auth/refresh", headers=csrf(c) if headers is None else headers)


# ---------------- access token ----------------
def test_access_token_is_a_short_lived_hs256_jwt():
    body = sign_up(new_client())
    header = jwt.get_unverified_header(body["access_token"])
    claims = jwt.decode(body["access_token"], options={"verify_signature": False})
    assert header["alg"] == "HS256"
    assert claims["sub"] == body["user"]["id"] and claims["typ"] == "access" and claims["sid"]
    assert claims["exp"] - claims["iat"] == settings.ACCESS_TOKEN_TTL_SECONDS


def test_cookies_are_httponly_and_scoped():
    c = new_client()
    r = c.post("/api/v1/auth/signup", json={"email": email(), "password": PASSWORD})
    cookies = r.headers.get_list("set-cookie")
    refresh_cookie = next(x for x in cookies if x.startswith("mtk_refresh="))
    csrf_cookie = next(x for x in cookies if x.startswith("mtk_csrf="))
    assert "HttpOnly" in refresh_cookie and "Path=/api/v1/auth" in refresh_cookie
    assert "samesite=lax" in refresh_cookie.lower()
    assert "HttpOnly" not in csrf_cookie  # the page must read it to echo it in X-CSRF-Token
    assert r.headers["cache-control"] == "no-store"


@pytest.mark.parametrize(
    "tamper",
    [
        lambda t, s: t[:-4] + ("AAAA" if not t.endswith("AAAA") else "BBBB"),  # bad signature
        lambda t, s: jwt.encode({**s, "exp": int(time.time()) - 5}, settings.jwt_secret, algorithm="HS256"),
        lambda t, s: jwt.encode(s, "x" * 40, algorithm="HS256"),  # wrong key
        lambda t, s: jwt.encode({**s, "typ": "refresh"}, settings.jwt_secret, algorithm="HS256"),
        lambda t, s: jwt.encode(s, None, algorithm="none"),  # alg=none must never be accepted
    ],
    ids=["signature", "expired", "wrong-key", "wrong-type", "alg-none"],
)
def test_invalid_access_tokens_are_rejected(tamper):
    c = new_client()
    body = sign_up(c)
    claims = jwt.decode(body["access_token"], options={"verify_signature": False})
    bad = tamper(body["access_token"], claims)
    assert c.get("/api/v1/me", headers=bearer(bad)).status_code == 401


def test_role_comes_from_the_database_not_the_token():
    c = new_client()
    body = sign_up(c)
    forged_claims = {**jwt.decode(body["access_token"], options={"verify_signature": False}), "role": "admin"}
    # Even a correctly signed token claiming "admin" gets no admin access while the database says "user".
    forged = jwt.encode(forged_claims, settings.jwt_secret, algorithm="HS256")
    assert c.get("/api/v1/admin/users", headers=bearer(forged)).status_code == 403


# ---------------- refresh rotation ----------------
def test_refresh_rotates_the_token_and_issues_a_new_access_token():
    c = new_client()
    sign_up(c)
    old_cookie = c.cookies.get("mtk_refresh")
    r = refresh(c)
    assert r.status_code == 200, r.text
    new_cookie = c.cookies.get("mtk_refresh")
    assert new_cookie and new_cookie != old_cookie
    assert c.get("/api/v1/me", headers=bearer(r.json()["access_token"])).status_code == 200


def test_refresh_needs_the_csrf_header():
    c = new_client()
    sign_up(c)
    assert refresh(c, headers={}).status_code == 403
    assert refresh(c, headers={"X-CSRF-Token": "wrong"}).status_code == 403
    assert refresh(c).status_code == 200


def test_refresh_without_cookie_is_401():
    assert new_client().post("/api/v1/auth/refresh").status_code == 401


def test_reused_refresh_token_revokes_the_whole_session(monkeypatch):
    monkeypatch.setattr(settings, "REFRESH_REUSE_GRACE_SECONDS", 0)
    c = new_client()
    body = sign_up(c)
    stolen = c.cookies.get("mtk_refresh")
    token_csrf = csrf(c)
    assert refresh(c).status_code == 200  # the real user rotates; `stolen` is now spent
    time.sleep(0.01)

    attacker = new_client()
    attacker.cookies.set("mtk_refresh", stolen, path="/api/v1/auth")
    attacker.cookies.set("mtk_csrf", token_csrf["X-CSRF-Token"])
    r = attacker.post("/api/v1/auth/refresh", headers=token_csrf)
    assert r.status_code == 401 and r.json()["error"]["reason"] == "refresh_reuse"
    # Reuse ends the session for everyone holding it: the real user's newer token and access token too.
    assert refresh(c).status_code == 401
    assert c.get("/api/v1/me", headers=bearer(body["access_token"])).status_code == 401


def test_concurrent_refresh_within_grace_does_not_revoke():
    c = new_client()
    sign_up(c)
    old = c.cookies.get("mtk_refresh")
    headers = csrf(c)
    assert refresh(c).status_code == 200
    other_tab = new_client()
    other_tab.cookies.set("mtk_refresh", old, path="/api/v1/auth")
    other_tab.cookies.set("mtk_csrf", headers["X-CSRF-Token"])
    r = other_tab.post("/api/v1/auth/refresh", headers=headers)
    assert r.status_code == 401 and r.json()["error"]["reason"] == "refresh_race"
    assert refresh(c).status_code == 200  # the session survived; the tab retries with the new cookie


def test_expired_session_cannot_refresh():
    c = new_client()
    body = sign_up(c)
    db = SessionLocal()
    try:
        s = db.query(AuthSession).filter(AuthSession.user_id == body["user"]["id"]).one()
        s.expires_at = utcnow() - timedelta(seconds=1)
        db.commit()
    finally:
        db.close()
    assert refresh(c).status_code == 401


# ---------------- logout ----------------
def test_logout_ends_the_session_immediately_and_clears_cookies():
    c = new_client()
    body = sign_up(c)
    r = c.post("/api/v1/auth/logout", headers=bearer(body["access_token"]))
    assert r.status_code == 204
    assert c.get("/api/v1/me", headers=bearer(body["access_token"])).status_code == 401  # no 15-minute window
    assert c.cookies.get("mtk_refresh") is None


def test_cookie_only_logout_needs_csrf():
    c = new_client()
    sign_up(c)
    assert c.post("/api/v1/auth/logout").status_code == 403
    assert c.post("/api/v1/auth/logout", headers=csrf(c)).status_code == 204


def test_logout_all_signs_out_every_device():
    addr = email()
    laptop, phone = new_client(), new_client()
    a = sign_up(laptop, addr)
    b = phone.post("/api/v1/auth/login", json={"email": addr, "password": PASSWORD}).json()
    assert laptop.post("/api/v1/auth/logout-all", headers=bearer(a["access_token"])).status_code == 204
    assert phone.get("/api/v1/me", headers=bearer(b["access_token"])).status_code == 401
    assert refresh(phone).status_code == 401


def test_legacy_opaque_session_tokens_still_work():
    db = SessionLocal()
    try:
        _, raw = create_access_key(db, email(), label="session")
    finally:
        db.close()
    assert new_client().get("/api/v1/me", headers=bearer(raw)).status_code == 200


# ---------------- password reset ----------------
def _link_token(outbox) -> str:
    match = re.search(r"reset-password\?token=([\w-]+)", outbox[-1].get_content())
    assert match
    return match.group(1)


def test_password_reset_flow(outbox):
    c = new_client()
    addr = email()
    body = sign_up(c, addr)
    r = c.post("/api/v1/auth/password/forgot", json={"email": addr.upper()})
    assert r.status_code == 202
    assert outbox and outbox[-1]["To"] == addr
    token = _link_token(outbox)

    assert (
        c.post("/api/v1/auth/password/reset", json={"token": token, "password": "brand new pass 42"}).status_code == 204
    )
    # Every session ended, the old password stopped working, the new one works, and the link is single-use.
    assert c.get("/api/v1/me", headers=bearer(body["access_token"])).status_code == 401
    login = lambda pw: c.post("/api/v1/auth/login", json={"email": addr, "password": pw}).status_code  # noqa: E731
    assert login(PASSWORD) == 401 and login("brand new pass 42") == 200
    again = c.post("/api/v1/auth/password/reset", json={"token": token, "password": "another pass 77"})
    assert again.status_code == 400


def test_forgot_password_does_not_reveal_accounts(outbox):
    c = new_client()
    addr = email()
    sign_up(c, addr)
    known = c.post("/api/v1/auth/password/forgot", json={"email": addr})
    unknown = c.post("/api/v1/auth/password/forgot", json={"email": email()})
    assert known.status_code == unknown.status_code == 202
    assert known.json()["detail"] == unknown.json()["detail"]
    assert len(outbox) == 1  # only the real account got an email


def test_reset_token_expires_and_only_the_newest_works(outbox):
    c = new_client()
    addr = email()
    sign_up(c, addr)
    c.post("/api/v1/auth/password/forgot", json={"email": addr})
    first = _link_token(outbox)
    c.post("/api/v1/auth/password/forgot", json={"email": addr})
    second = _link_token(outbox)
    assert c.post("/api/v1/auth/password/reset", json={"token": first, "password": "new pass 1234"}).status_code == 400
    db = SessionLocal()
    try:
        for t in db.query(PasswordResetToken).all():
            t.expires_at = utcnow() - timedelta(seconds=1)
        db.commit()
    finally:
        db.close()
    assert c.post("/api/v1/auth/password/reset", json={"token": second, "password": "new pass 1234"}).status_code == 400


def test_reset_tokens_are_stored_hashed(outbox):
    c = new_client()
    addr = email()
    sign_up(c, addr)
    c.post("/api/v1/auth/password/forgot", json={"email": addr})
    raw = _link_token(outbox)
    db = SessionLocal()
    try:
        assert db.query(PasswordResetToken).filter(PasswordResetToken.token_hash == raw).count() == 0
        assert db.query(RefreshToken).filter(RefreshToken.token_hash == raw).count() == 0
    finally:
        db.close()


def test_forgot_password_is_rate_limited(outbox):
    c = new_client()
    addr = email()
    codes = [
        c.post("/api/v1/auth/password/forgot", json={"email": addr}).status_code
        for _ in range(settings.PASSWORD_RESET_RATE_LIMIT_PER_HOUR + 1)
    ]
    assert codes[-1] == 429


def test_change_password_keeps_this_device_and_signs_out_others():
    addr = email()
    laptop, phone = new_client(), new_client()
    a = sign_up(laptop, addr)
    b = phone.post("/api/v1/auth/login", json={"email": addr, "password": PASSWORD}).json()
    wrong = laptop.post(
        "/api/v1/auth/password/change",
        json={"current_password": "not it at all", "new_password": "changed pass 99"},
        headers=bearer(a["access_token"]),
    )
    assert wrong.status_code == 400
    ok = laptop.post(
        "/api/v1/auth/password/change",
        json={"current_password": PASSWORD, "new_password": "changed pass 99"},
        headers=bearer(a["access_token"]),
    )
    assert ok.status_code == 204
    assert laptop.get("/api/v1/me", headers=bearer(a["access_token"])).status_code == 200
    assert phone.get("/api/v1/me", headers=bearer(b["access_token"])).status_code == 401


# ---------------- admin role ----------------
def _make_admin(user_id: str) -> None:
    db = SessionLocal()
    try:
        db.get(User, user_id).role = "admin"
        db.commit()
    finally:
        db.close()


def test_admin_endpoints_need_the_admin_role():
    c = new_client()
    user = sign_up(c)
    for method, path in [("get", "/api/v1/admin/users"), ("get", "/api/v1/admin/stats")]:
        assert getattr(c, method)(path, headers=bearer(user["access_token"])).status_code == 403
    assert c.get("/api/v1/admin/users").status_code == 401


def test_admin_can_list_users_change_roles_and_force_sign_out():
    admin_c, user_c = new_client(), new_client()
    admin = sign_up(admin_c)
    _make_admin(admin["user"]["id"])
    user = sign_up(user_c)
    h = bearer(admin["access_token"])

    listed = admin_c.get("/api/v1/admin/users", headers=h)
    assert listed.status_code == 200
    row = next(u for u in listed.json() if u["id"] == user["user"]["id"])
    assert row["role"] == "user" and row["active_sessions"] == 1 and row["has_password"]

    promoted = admin_c.patch(f"/api/v1/admin/users/{user['user']['id']}", json={"role": "admin"}, headers=h)
    assert promoted.status_code == 200 and promoted.json()["role"] == "admin"
    assert user_c.get("/api/v1/admin/stats", headers=bearer(user["access_token"])).status_code == 200
    assert (
        admin_c.patch(f"/api/v1/admin/users/{user['user']['id']}", json={"role": "root"}, headers=h).status_code == 422
    )

    assert admin_c.post(f"/api/v1/admin/users/{user['user']['id']}/sign-out", headers=h).status_code == 204
    assert user_c.get("/api/v1/me", headers=bearer(user["access_token"])).status_code == 401
    stats = admin_c.get("/api/v1/admin/stats", headers=h).json()
    assert stats["users"] >= 2 and stats["admins"] >= 1


def test_admin_cannot_demote_themselves():
    c = new_client()
    admin = sign_up(c)
    _make_admin(admin["user"]["id"])
    r = c.patch(
        f"/api/v1/admin/users/{admin['user']['id']}", json={"role": "user"}, headers=bearer(admin["access_token"])
    )
    assert r.status_code == 409


def test_set_role_cli_makes_the_first_admin():
    from app import cli

    c = new_client()
    addr = email()
    body = sign_up(c, addr)
    assert cli._set_role(addr, "admin") == 0
    assert c.get("/api/v1/admin/stats", headers=bearer(body["access_token"])).status_code == 200
    assert cli._set_role("nobody@example.com", "admin") == 1


def test_access_token_ttl_setting_is_respected(monkeypatch):
    monkeypatch.setattr(settings, "ACCESS_TOKEN_TTL_SECONDS", 120)
    body = sign_up(new_client())
    claims = jwt.decode(body["access_token"], options={"verify_signature": False})
    assert claims["exp"] - claims["iat"] == 120 and body["expires_in"] == 120


def test_decode_rejects_garbage():
    assert auth_sessions.decode_access_token("not.a.jwt") is None
    assert auth_sessions.looks_like_jwt("mtk_abc.def.ghi") is False
