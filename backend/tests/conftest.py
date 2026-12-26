from __future__ import annotations

import os
from collections.abc import AsyncGenerator
from pathlib import Path

import httpx
import pytest
import pytest_asyncio

from app.core.config import get_settings
from app.core.database import configure_database, engine, run_migrations
from app.main import create_app


@pytest_asyncio.fixture
async def test_client(tmp_path: Path, monkeypatch) -> AsyncGenerator[httpx.AsyncClient, None]:
    db_file = tmp_path / "test_intellideploy.db"
    db_url = f"sqlite+aiosqlite:///{db_file.as_posix()}"

    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("SESSION_SECRET", "test-session-secret-with-at-least-32-chars-012345")
    monkeypatch.setenv("GITHUB_WEBHOOK_SECRET", "test-webhook-secret-value")
    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:3000")
    monkeypatch.setenv("COOKIE_SECURE", "false")
    monkeypatch.setenv("AUTH_RATE_LIMIT_MAX_ATTEMPTS", "5")
    monkeypatch.setenv("AUTH_RATE_LIMIT_WINDOW_SECONDS", "300")
    monkeypatch.setenv("AUTH_LOCKOUT_SECONDS", "60")

    get_settings.cache_clear()
    configure_database(db_url)
    await run_migrations(db_url)

    app = create_app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client

    await engine.dispose()
    get_settings.cache_clear()


async def register_and_get_csrf(client: httpx.AsyncClient, email: str, password: str = "StrongPassword123!") -> str:
    res = await client.post("/api/auth/register", json={"email": email, "password": password})
    assert res.status_code == 201, res.text
    csrf = res.json().get("csrf_token") or client.cookies.get("intellideploy_csrf", "")
    assert csrf
    return csrf


@pytest.fixture
def github_member(monkeypatch):
    """GitHub's repository response for manual attachment integration tests."""
    import app.api.reports as reports
    def provider(req):
        if req.headers.get("authorization") != "Bearer member":
            return httpx.Response(401)
        if req.url.path == "/user":
            return httpx.Response(200, json={"id": 7})
        return httpx.Response(200, json={"id": 123, "full_name": req.url.path.removeprefix("/repos/"),
                                        "permissions": {"push": True}})
    monkeypatch.setattr(reports, "client", lambda origin, auth: httpx.AsyncClient(
        transport=httpx.MockTransport(provider), base_url=origin, headers={"Authorization": auth}))
