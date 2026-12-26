import json
from datetime import timedelta

import httpx
import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select

from app.core import database
from app.core.config import get_settings
from app.models.auth import DockerFeed, utcnow
from tests.conftest import register_and_get_csrf

ROOT = "/api/docker"


@pytest.mark.asyncio
async def test_hub_import_sync_tags_and_isolation(test_client, monkeypatch):
    assert (await test_client.get(ROOT)).status_code == 401
    headers = {"X-CSRF-Token": await register_and_get_csrf(test_client, "hub@example.com")}
    monkeypatch.setattr(get_settings(), "docker_connection_key", Fernet.generate_key().decode())
    original = httpx.AsyncClient
    token = "dckr_pat_exampleOnly123"
    pulls = 0

    def fake(req):
        assert req.url.host == "hub.docker.com"
        if req.url.path == "/v2/auth/token":
            assert "authorization" not in req.headers
            if json.loads(req.content) != {"identifier": "sample", "secret": token}:
                return httpx.Response(401, json={"detail": "provider error hidden"})
            return httpx.Response(200, json={"access_token": "temporary-hub-token"})
        assert req.headers["authorization"] == "Bearer temporary-hub-token"
        if req.url.path.endswith("/tags"):
            assert req.url.path == "/v2/namespaces/acme/repositories/web/tags"
            return httpx.Response(200, json={"count": 1, "results": [{"name": "stable", "digest": "sha256:x",
                "full_size": 4020, "images": [{"os": "linux", "architecture": "amd64"}]}]})
        assert req.url.path == "/v2/namespaces/acme/repositories"
        first = req.url.params["page"] == "1"
        return httpx.Response(200, json={"next": "https://other.invalid/page" if first else None, "count": 2,
            "results": [{"name": "web" if first else "api", "namespace": "acme", "pull_count": pulls,
                         "is_private": first, "unrelated": "must be filtered"}]})

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: original(transport=httpx.MockTransport(fake), **kw))
    payload = {"mode": "token", "account": "sample", "namespace": "acme"}
    authorized = {**headers, "Authorization": "Bearer " + token}
    assert (await test_client.put(ROOT + "/hub", json=payload)).status_code == 403
    assert (await test_client.put(ROOT + "/hub", json=payload, headers=headers)).status_code == 400
    res = await test_client.put(ROOT + "/hub", headers=authorized, json=payload)
    assert res.status_code == 200, res.text
    assert "no-store" in res.headers["cache-control"]
    assert token not in res.text and "temporary-hub" not in res.text and "must be filtered" not in res.text
    assert [repo["name"] for repo in res.json()["records"]] == ["api", "web"]
    async with database.SessionLocal() as db:
        saved = await db.scalar(select(DockerFeed))
        assert saved.encrypted_token and token not in saved.encrypted_token
    bad = await test_client.put(ROOT + "/hub", headers={**headers, "Authorization": "Bearer dckr_pat_invalid01"},
                                json=payload)
    assert bad.status_code == 403 and "provider error" not in bad.text
    assert (await test_client.get(ROOT + "/hub/unknown/tags")).status_code == 404
    tag = (await test_client.get(ROOT + "/hub/web/tags")).json()["items"][0]
    assert tag["bytes"] == 4020 and tag["platforms"] == ["linux/amd64"]
    assert (await test_client.post(ROOT + "/hub/sync")).status_code == 403
    same = await test_client.post(ROOT + "/hub/sync", headers=headers)
    assert len(same.json()["changes"]) == 1
    health = await test_client.post("/api/connections/hub/test", headers=headers)
    assert health.json()["status"] == "connected" and health.json()["synced_at"]
    assert token not in health.text
    pulls = 9
    changed = await test_client.post(ROOT + "/hub/sync", headers=headers)
    assert changed.json()["changes"][0]["updated"] == 2
    assert (await test_client.get("/api/infrastructure/status")).json()["docker_hub_namespace"] == "acme"
    test_client.cookies.clear()
    await register_and_get_csrf(test_client, "other@example.com")
    assert (await test_client.get(ROOT)).json() == {"engine": None, "hub": None}
    assert (await test_client.get(ROOT + "/hub/web/tags")).status_code == 404


@pytest.mark.asyncio
async def test_public_import_without_credentials_and_disconnect(test_client, monkeypatch):
    headers = {"X-CSRF-Token": await register_and_get_csrf(test_client, "public@example.com")}
    original = httpx.AsyncClient

    def fake(req):
        assert req.method == "GET" and "authorization" not in req.headers
        return httpx.Response(200, json={"count": 0, "results": []})

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: original(transport=httpx.MockTransport(fake), **kw))
    res = await test_client.put(ROOT + "/hub", headers=headers, json={"mode": "public", "account": "example"})
    assert res.json()["records"] == [] and res.json()["authenticated"] is False
    assert (await test_client.delete(ROOT + "/hub")).status_code == 403
    assert (await test_client.delete(ROOT + "/hub", headers=headers)).status_code == 200
    assert (await test_client.get(ROOT)).json()["hub"] is None


@pytest.mark.asyncio
async def test_collector_is_upload_only_and_revocable(test_client):
    headers = {"X-CSRF-Token": await register_and_get_csrf(test_client, "engine@example.com")}
    pair = ROOT + "/engine/pair"
    upload = ROOT + "/engine/snapshot"
    assert (await test_client.post(pair)).status_code == 403
    secret = (await test_client.post(pair, headers=headers)).json()["token"]
    assert secret not in (await test_client.get(ROOT)).text
    agent = {"Authorization": "Bearer " + secret}
    snapshot = {"version": "29.10.1", "records": [
        {"id": "a"*64, "kind": "container", "name": "checkout", "image": "acme/api:1", "state": "running"},
        {"id": "b"*64, "kind": "image", "name": "acme/api:1", "size": "200MB"}]}
    assert (await test_client.post(upload, headers=headers, json=snapshot)).status_code == 401
    bad = await test_client.post(upload, headers=agent, json={**snapshot, "env": "hidden-field"})
    assert bad.status_code == 422 and "hidden-field" not in bad.text
    assert (await test_client.post(upload, headers=agent, json=snapshot)).json() == {"accepted": 2}
    assert (await test_client.post(upload, headers=agent, json=snapshot)).status_code == 429
    inventory = (await test_client.get(ROOT)).json()["engine"]
    assert len(inventory["records"]) == 2 and inventory["changes"][0]["added"] == 2
    async with database.SessionLocal() as db:
        feed = await db.scalar(select(DockerFeed))
        assert feed.collector_digest != secret and not feed.encrypted_token
        feed.synced_at = utcnow() - timedelta(minutes=1)
        await db.commit()
    snapshot["records"][0]["state"] = "exited"
    assert (await test_client.post(upload, headers=agent, json=snapshot)).status_code == 200
    assert (await test_client.get(ROOT)).json()["engine"]["changes"][0]["updated"] == 1
    new = (await test_client.post(pair, headers=headers)).json()["token"]
    assert (await test_client.post(upload, headers=agent, json=snapshot)).status_code == 401
    async with database.SessionLocal() as db:
        feed = await db.scalar(select(DockerFeed))
        feed.expires_at = utcnow() - timedelta(seconds=1)
        await db.commit()
    assert (await test_client.post(upload, headers={"Authorization":"Bearer "+new}, json=snapshot)).status_code == 401
    assert (await test_client.delete(ROOT + "/engine", headers=headers)).status_code == 200
    test_client.cookies.clear()
    assert (await test_client.get(ROOT, headers=agent)).status_code == 401


@pytest.mark.asyncio
async def test_anonymous_inventory_stops_before_restricted_page(test_client, monkeypatch):
    headers = {"X-CSRF-Token": await register_and_get_csrf(test_client, "preview@example.com")}
    original = httpx.AsyncClient

    def first_only(req):
        assert "authorization" not in req.headers
        if req.url.params["page"] == "2":
            return httpx.Response(403, text="pagination offset too large")
        assert req.url.params["page"] == "1"
        return httpx.Response(200, json={"count": 122, "next": "https://hub.docker.com/page-two",
            "results": [{"name": f"repo-{i}", "namespace": "docker", "is_private": False}
                        for i in range(100)]})

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: original(transport=httpx.MockTransport(first_only), **kw))
    res = await test_client.put(ROOT + "/hub", headers=headers, json={"mode": "public", "account": "docker"})
    assert res.status_code == 200
    assert len(res.json()["records"]) == 100
    assert res.json()["repository_count"] == 122
