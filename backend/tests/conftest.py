from __future__ import annotations

import os
from collections.abc import AsyncGenerator
from pathlib import Path

import httpx
import pytest_asyncio

from app.core.config import get_settings
from app.core.database import configure_database, engine, run_migrations
from app.core.security import auth_rate_limiter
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
    auth_rate_limiter.reset()
    configure_database(db_url)
    await run_migrations(db_url)

    app = create_app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client

    await engine.dispose()
    get_settings.cache_clear()
    auth_rate_limiter.reset()


async def register_and_get_csrf(client: httpx.AsyncClient, email: str, password: str = "StrongPassword123!") -> str:
    res = await client.post("/api/auth/register", json={"email": email, "password": password})
    assert res.status_code == 201, res.text
    csrf = res.json().get("csrf_token") or client.cookies.get("intellideploy_csrf", "")
    assert csrf
    return csrf
