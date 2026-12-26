from datetime import timedelta

import httpx
import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select

from app.core import database
from app.core.config import get_settings
from app.models.auth import DockerFeed, GithubConnection, utcnow
from tests.conftest import register_and_get_csrf


@pytest.mark.asyncio
async def test_saved_connections_isolated_and_recoverable(test_client, monkeypatch):
    root = "/api/connections"
    assert (await test_client.get(root)).status_code == 401
    headers = {"X-CSRF-Token": await register_and_get_csrf(test_client, "connections@example.com")}
    assert all(row["status"] == "not connected" for row in (await test_client.get(root)).json())
    original = httpx.AsyncClient
    monkeypatch.setattr(get_settings(), "vercel_connection_key", Fernet.generate_key().decode())
    outcome = 200
    def provider(req):
        if req.url.host == "api.vercel.com":
            assert req.headers["authorization"] == "Bearer vc-example"
            if req.url.path == "/v9/projects/site":
                return httpx.Response(200, json={"id": "site", "accountId": "team_site", "name": "Site",
                                                "link": {"type": "github", "org": "owner", "repo": "api"}})
            return httpx.Response(200, json={"projects": []})
        assert req.url.host == "api.github.com"
        assert req.headers["authorization"] == "Bearer gh-example"
        if outcome == 504:
            raise httpx.ReadTimeout("private upstream details")
        rows = {"/user": {"login": "owner", "id": 7}, "/user/repos": [],
                "/repos/owner/api": {"id": 55, "full_name": "owner/api", "permissions": {"push": True}}}
        return httpx.Response(outcome, json=rows[req.url.path])
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: original(transport=httpx.MockTransport(provider), **kw))
    assert (await test_client.put(root + "/github", headers={"Authorization": "Bearer gh-example"})).status_code == 403
    saved = await test_client.put(root + "/github", headers={**headers, "Authorization": "Bearer gh-example"})
    assert saved.json()["account"] == "owner" and "gh-example" not in saved.text
    async with database.SessionLocal() as db:
        row = await db.scalar(select(GithubConnection))
        assert row.encrypted_token and "gh-example" not in row.encrypted_token
    assert (await test_client.get("/api/reports/repositories?page=2")).json() == []
    assert (await test_client.put("/api/reports/vercel/connection", headers={**headers, "Authorization": "Bearer vc-example"})).is_success
    pid = (await test_client.post("/api/projects", headers=headers, json={"name": "Service"})).json()["id"]
    linked = await test_client.post("/api/reports/links/vercel/site?team=team_site&target=" + pid, headers=headers)
    assert linked.is_success, linked.text
    mapped = await test_client.patch("/api/projects/" + pid, headers=headers,
                                     json={"docker_image": "owner/api:v1", "health_url": "https://example.org"})
    assert mapped.json()["docker_image"] == "owner/api:v1" and mapped.json()["vercel_project_id"] == "site"
    assert mapped.json()["repositories"][0]["verified"]
    synced = saved.json()["synced_at"]
    for outcome, expected in [(401, "expired"), (429, "error"), (504, "error")]:
        tested = (await test_client.post(root + "/github/test", headers=headers)).json()
        assert tested["status"] == expected and tested["synced_at"] == synced
        assert tested["message"] and "gh-example" not in str(tested)
        assert (await test_client.get(root + "/github")).json() == tested
        assert (await test_client.post(root + "/vercel/test", headers=headers)).json()["status"] == "connected"
    outcome = 200
    assert (await test_client.post(root + "/github/test", headers=headers)).json()["message"] is None
    test_client.cookies.clear()
    other = {"X-CSRF-Token": await register_and_get_csrf(test_client, "other-connections@example.com")}
    assert all(row["status"] == "not connected" for row in (await test_client.get(root)).json())
    await test_client.delete(root + "/github", headers=other)
    test_client.cookies.clear()
    login = await test_client.post("/api/auth/login", json={"email":"connections@example.com","password":"StrongPassword123!"})
    headers = {"X-CSRF-Token":login.json()["csrf_token"]}
    assert (await test_client.get(root + "/github")).json()["status"] == "connected"
    assert (await test_client.delete(root + "/github", headers=headers)).json()["status"] == "not connected"
    assert not (await test_client.get("/api/projects")).json()["items"][0]["repositories"][0]["verified"]


@pytest.mark.asyncio
async def test_desktop_card_uses_real_uploads_and_key_expiry(test_client):
    headers = {"X-CSRF-Token": await register_and_get_csrf(test_client, "collector@example.com")}
    pair = (await test_client.post("/api/docker/engine/pair", headers=headers)).json()
    endpoint = "/api/connections/engine/test"
    pending = await test_client.post(endpoint, headers=headers)
    assert pending.json()["status"] == "pending" and pair["token"] not in pending.text
    upload = await test_client.post("/api/docker/engine/snapshot", headers={"Authorization": "Bearer " + pair["token"]},
                                    json={"version": "27", "records": []})
    assert upload.is_success
    assert (await test_client.post(endpoint, headers=headers)).json()["status"] == "connected"
    async with database.SessionLocal() as db:
        row = await db.scalar(select(DockerFeed))
        row.synced_at = utcnow() - timedelta(minutes=5)
        row.expires_at = utcnow() + timedelta(hours=6)
        await db.commit()
    assert (await test_client.post(endpoint, headers=headers)).json()["status"] == "error"
    async with database.SessionLocal() as db:
        row = await db.scalar(select(DockerFeed))
        row.expires_at = utcnow() - timedelta(seconds=1)
        await db.commit()
    assert (await test_client.get("/api/connections/engine")).json()["status"] == "expired"


@pytest.mark.asyncio
async def test_engine_metrics_offline_rotation_and_revocation(test_client):
    headers = {"X-CSRF-Token": await register_and_get_csrf(test_client, "metrics@example.com")}
    pair = "/api/docker/engine/pair"
    upload = "/api/docker/engine/snapshot"
    key = (await test_client.post(pair, headers=headers)).json()["token"]
    digest = "sha256:" + "a" * 64
    snapshot = {"version": "27", "records": [
        {"id": "a" * 64, "kind": "container", "name": "test", "image": "example:v1",
         "state": "exited", "health": "none", "restarts": 2, "cpu_percent": 0,
         "memory_bytes": 1024, "memory_limit_bytes": 4096},
        {"id": "b" * 64, "kind": "image", "name": "example:v1", "digest": digest},
    ]}
    agent = {"Authorization": "Bearer " + key}
    assert (await test_client.post(upload, headers=agent, json=snapshot)).is_success
    feed = (await test_client.get("/api/docker")).json()["engine"]
    assert feed["online"] and feed["records"][0]["restarts"] == 2
    assert feed["records"][1]["digest"] == digest
    async with database.SessionLocal() as db:
        row = await db.scalar(select(DockerFeed))
        row.synced_at = utcnow() - timedelta(seconds=181)
        await db.commit()
    assert not (await test_client.get("/api/docker")).json()["engine"]["online"]
    replacement = (await test_client.post(pair, headers=headers)).json()["token"]
    assert (await test_client.post(upload, headers=agent, json=snapshot)).status_code == 401
    assert (await test_client.post(upload, headers={"Authorization": "Bearer " + replacement}, json=snapshot)).is_success
    await test_client.delete("/api/docker/engine", headers=headers)
    assert (await test_client.post(upload, headers={"Authorization": "Bearer " + replacement}, json=snapshot)).status_code == 401
