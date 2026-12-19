import httpx
import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select

from app.core import database
from app.core.config import get_settings
from app.models.auth import VercelConnection
from tests.conftest import register_and_get_csrf


@pytest.mark.asyncio
async def test_saved_vercel_connection(test_client, monkeypatch):
    cfg = get_settings()
    monkeypatch.setattr(cfg, "vercel_connection_key", Fernet.generate_key().decode())
    root = "/api/reports/vercel/"
    path = root + "connection"
    email = "owner@example.com"
    headers = {"X-CSRF-Token": await register_and_get_csrf(test_client, email)}
    token = "Bearer example-vercel-token"
    original = httpx.AsyncClient

    def provider(request):
        assert request.url.host == "api.vercel.com"
        assert request.url.params["slug"] == "workspace"
        if request.headers["authorization"] == "Bearer bad":
            return httpx.Response(401)
        assert request.headers["authorization"] == token
        return httpx.Response(200, json={"projects": [{"id": "prj_demo", "name": "Demo"}]})

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: original(transport=httpx.MockTransport(provider), **kw))
    assert (await test_client.put(path, headers={"Authorization": token})).status_code == 403
    save = await test_client.put(path + "?team=workspace", headers={**headers, "Authorization": token})
    assert save.json() == {"saved": True, "team": "workspace"}
    async with database.SessionLocal() as db:
        row = await db.scalar(select(VercelConnection))
        assert row and "example-vercel-token" not in row.encrypted_token
    bad = await test_client.put(path + "?team=workspace", headers={**headers, "Authorization": "Bearer bad"})
    assert bad.status_code == 403
    await test_client.post("/api/auth/logout", headers=headers)
    assert (await test_client.get(path)).status_code == 401
    await register_and_get_csrf(test_client, "other@example.com")
    assert not (await test_client.get(path)).json()["saved"]
    assert (await test_client.get(root + "projects")).status_code == 400

    test_client.cookies.clear()
    login = await test_client.post("/api/auth/login", json={"email": email, "password": "StrongPassword123!"})
    headers = {"X-CSRF-Token": login.json()["csrf_token"]}
    assert (await test_client.get(path)).json() == save.json()
    assert (await test_client.get(root + "projects?team=workspace")).json()[0]["name"] == "Demo"
    token = "Bearer replacement"
    assert (await test_client.put(path + "?team=workspace", headers={**headers, "Authorization": token})).is_success
    assert (await test_client.get(root + "projects?team=workspace")).is_success
    assert (await test_client.delete(path)).status_code == 403
    assert (await test_client.delete(path, headers=headers)).json()["saved"] is False
    assert (await test_client.get(root + "projects")).status_code == 400
    async with database.SessionLocal() as db:
        assert await db.scalar(select(VercelConnection)) is None
