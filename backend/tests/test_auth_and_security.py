from __future__ import annotations

import pytest

from app.core.config import Settings, get_settings
from tests.conftest import register_and_get_csrf


@pytest.mark.asyncio
async def test_anonymous_access_denied(test_client):
    res = await test_client.get("/api/projects")
    assert res.status_code == 401
    res2 = await test_client.get("/api/dashboard/overview")
    assert res2.status_code == 401


@pytest.mark.asyncio
async def test_session_revocation_on_logout_and_csrf_protection(test_client):
    csrf = await register_and_get_csrf(test_client, "sec@example.com")

    # Missing/wrong CSRF token is blocked on state-changing requests
    bad_csrf = await test_client.post(
        "/api/projects",
        json={"name": "Blocked"},
        headers={"X-CSRF-Token": "wrong-token"},
    )
    assert bad_csrf.status_code == 403

    # Disallowed Origin is blocked
    bad_origin = await test_client.post(
        "/api/projects",
        json={"name": "Blocked"},
        headers={"X-CSRF-Token": csrf, "Origin": "https://evil.example"},
    )
    assert bad_origin.status_code == 403

    # Valid CSRF creates project
    ok = await test_client.post(
        "/api/projects",
        json={"name": "Allowed"},
        headers={"X-CSRF-Token": csrf},
    )
    assert ok.status_code == 201

    # Capture session cookie, logout, and verify old cookie cannot be reused
    old_cookie = test_client.cookies.get("intellideploy_session")
    assert old_cookie
    out = await test_client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf})
    assert out.status_code == 204

    test_client.cookies.set("intellideploy_session", old_cookie)
    reused = await test_client.get("/api/auth/me")
    assert reused.status_code == 401


@pytest.mark.asyncio
async def test_existing_user_can_sign_in_and_receive_a_valid_session(test_client):
    email = "returning@example.com"
    password = "StrongPassword123!"
    await register_and_get_csrf(test_client, email, password)
    test_client.cookies.clear()

    response = await test_client.post(
        "/api/auth/login",
        json={"email": f"  {email.upper()}  ", "password": password},
    )

    assert response.status_code == 200, response.text
    assert response.json()["email"] == email
    assert response.json()["csrf_token"]
    assert test_client.cookies.get("intellideploy_session")
    assert test_client.cookies.get("intellideploy_csrf") == response.json()["csrf_token"]

    current_user = await test_client.get("/api/auth/me")
    assert current_user.status_code == 200, current_user.text
    assert current_user.json()["email"] == email


@pytest.mark.asyncio
async def test_demo_login_is_development_only_and_reuses_demo_account(test_client, monkeypatch):
    headers = {"Origin": "http://localhost:3000"}

    disabled = await test_client.post("/api/auth/demo", headers=headers)
    assert disabled.status_code == 404

    monkeypatch.setenv("APP_ENV", "development")
    get_settings.cache_clear()
    first = await test_client.post("/api/auth/demo", headers=headers)
    assert first.status_code == 200, first.text
    assert first.json()["email"] == "demo@intellideploy.local"
    assert test_client.cookies.get("intellideploy_session")
    project_page = await test_client.get("/api/projects?limit=20&offset=0")
    assert project_page.status_code == 200
    assert project_page.json()["total"] == 1
    project = project_page.json()["items"][0]
    assert project["health_url"] == "https://kavithahotel.vercel.app/"
    metrics = await test_client.get(f"/api/monitoring/metrics?project_id={project['id']}&limit=40")
    assert metrics.status_code == 200
    assert len([metric for metric in metrics.json() if metric["source"] == "demo-sample"]) == 12
    overview = await test_client.get("/api/dashboard/overview")
    assert overview.status_code == 200
    assert overview.json()["demo_data"] is True
    assert len(overview.json()["series"]["cpu"]) == 12
    assert len(overview.json()["readiness"][0]["checks"]) == 4

    first_id = first.json()["id"]
    test_client.cookies.clear()
    second = await test_client.post("/api/auth/demo", headers=headers)
    assert second.status_code == 200, second.text
    assert second.json()["id"] == first_id

    monkeypatch.setenv("APP_ENV", "production")
    get_settings.cache_clear()
    denied = await test_client.post("/api/auth/demo", headers=headers)
    assert denied.status_code == 404


@pytest.mark.asyncio
async def test_login_rate_limiting_and_lockout(test_client):
    await register_and_get_csrf(test_client, "ratelimit@example.com")
    test_client.cookies.clear()

    # Make repeated failed login attempts until 429 triggers
    statuses = []
    for _ in range(6):
        r = await test_client.post(
            "/api/auth/login",
            json={"email": "ratelimit@example.com", "password": "WrongPassword123!"},
        )
        statuses.append(r.status_code)
    assert 401 in statuses
    assert 429 in statuses


def test_production_requires_explicit_strong_secrets():
    cfg = Settings(
        APP_ENV="production",
        SESSION_SECRET="replace-with-a-long-random-local-secret",
        COOKIE_SECURE=True,
        CORS_ORIGINS="https://app.example.com",
    )
    with pytest.raises(RuntimeError):
        cfg.validate_startup()

    cfg_insecure_cookie = Settings(
        APP_ENV="production",
        SESSION_SECRET="a-very-long-cryptographically-random-secret-key-999",
        COOKIE_SECURE=False,
        CORS_ORIGINS="https://app.example.com",
    )
    with pytest.raises(RuntimeError):
        cfg_insecure_cookie.validate_startup()

    valid_cfg = Settings(
        APP_ENV="production",
        SESSION_SECRET="a-very-long-cryptographically-random-secret-key-999",
        COOKIE_SECURE=True,
        CORS_ORIGINS="https://app.example.com",
    )
    valid_cfg.validate_startup()
