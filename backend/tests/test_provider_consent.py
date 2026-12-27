from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select

from app.api import reports
from app.core import database
from app.core.config import get_settings
from app.models.auth import DockerPairing, GithubConnection, utcnow
from app.services import provider_consent
from tests.conftest import register_and_get_csrf


@pytest.mark.asyncio
async def test_github_state_installation_ownership_and_refresh(test_client, monkeypatch):
    settings = get_settings()
    for name, value in {
        "github_connect_app_slug": "fixture-app", "github_connect_client_id": "fixture-id",
        "github_connect_client_secret": "fixture-secret", "vercel_connection_key": Fernet.generate_key().decode(),
        "github_connect_callback_url": "http://localhost:8000/api/connections/github/callback",
    }.items():
        monkeypatch.setattr(settings, name, value)
    real_client = httpx.AsyncClient
    calls = []

    async def exchange(provider, **data):
        calls.append(data)
        if data.get("grant_type") == "refresh_token":
            assert data["refresh_token"] == "fixture-refresh"
        else:
            assert len(data["code_verifier"]) == 43
        return {"access_token": "fixture-access", "refresh_token": "fixture-refresh", "expires_in": 3600}

    def api(request):
        payload = {
            "/user": {"id": 17, "login": "example"},
            "/user/installations": {"installations": [{"id": 4}]},
            "/user/installations/4/repositories": {"repositories": []},
        }
        return httpx.Response(200, json=payload[request.url.path])

    monkeypatch.setattr(provider_consent, "exchange", exchange)
    monkeypatch.setattr(reports, "client", lambda *_: real_client(transport=httpx.MockTransport(api), base_url=reports.GH))
    owner = {"X-CSRF-Token": await register_and_get_csrf(test_client, "owner-approval@example.com")}
    owner_cookies = httpx.Cookies(test_client.cookies)
    path = "/api/connections/github"

    async def state():
        response = await test_client.post(path + "/authorize", headers=owner)
        query = parse_qs(urlsplit(response.json()["url"]).query)
        assert query["code_challenge_method"] == ["S256"]
        return query["state"][0]

    nonce = await state()
    assert (await test_client.get(path + "/callback", params={"state": "wrong", "code": "code"})).status_code == 403
    test_client.cookies.clear()
    await register_and_get_csrf(test_client, "other-approval@example.com")
    assert (await test_client.get(path + "/callback", params={"state": nonce, "code": "code"})).status_code == 403
    assert calls == []
    test_client.cookies = owner_cookies
    callback = await test_client.get(path + "/callback", params={"state": nonce, "code": "code", "installation_id": "5"})
    assert "result=failed" in callback.headers["location"]
    callback = await test_client.get(path + "/callback", params={"state": await state(), "code": "code", "installation_id": "4"})
    assert "result=connected" in callback.headers["location"]
    assert "fixture-access" not in callback.text
    assert (await test_client.get(path)).json()["status"] == "connected"
    async with database.SessionLocal() as db:
        row = await db.scalar(select(GithubConnection))
        assert "fixture-access" not in row.encrypted_token
        assert "fixture-refresh" not in row.encrypted_refresh_token
        row.access_expires_at = utcnow() - timedelta(seconds=1)
        await db.commit()
    assert (await test_client.get("/api/reports/repositories")).json() == []
    assert calls[-1]["grant_type"] == "refresh_token"


@pytest.mark.asyncio
async def test_vercel_uses_confirmed_installation_only(test_client, monkeypatch):
    settings = get_settings()
    for name, value in {
        "vercel_integration_slug": "fixture", "vercel_integration_client_id": "fixture-id",
        "vercel_integration_client_secret": "fixture-secret",
        "vercel_integration_callback_url": "http://localhost:8000/api/connections/vercel/callback",
    }.items():
        monkeypatch.setattr(settings, name, value)
    real_client = httpx.AsyncClient
    calls = []

    async def exchange(provider, **data):
        calls.append(data)
        if data["grant_type"] == "authorization_code":
            return {"installation_id": "icfg_example", "team_id": "team_example", "access_token": "discard-me"}
        assert data["installation_id"] == "icfg_example"
        return {"access_token": "short-lived", "installation_id": "icfg_example", "expires_in": 3600}

    def api(request):
        assert request.headers["Authorization"] == "Bearer short-lived"
        assert request.url.params["teamId"] == "team_example"
        return httpx.Response(200, json={"projects": []})

    monkeypatch.setattr(provider_consent, "exchange", exchange)
    monkeypatch.setattr(reports, "client", lambda _, bearer: real_client(
        transport=httpx.MockTransport(api), base_url=reports.VC, headers={"Authorization": bearer},
    ))
    headers = {"X-CSRF-Token": await register_and_get_csrf(test_client, "vercel-approval@example.com")}
    path = "/api/connections/vercel"
    url = (await test_client.post(path + "/authorize", headers=headers)).json()["url"]
    state = parse_qs(urlsplit(url).query)["state"][0]
    result = await test_client.get(path + "/callback", params={
        "state": state, "code": "fixture", "teamId": "team_forged", "configurationId": "icfg_forged",
    })
    assert "result=connected" in result.headers["location"]
    assert [call["grant_type"] for call in calls] == ["authorization_code", "client_credentials"]
    assert (await test_client.get("/api/reports/vercel/connection")).json() == {"saved": True, "team": "team_example"}
    assert (await test_client.delete("/api/reports/vercel/connection", headers=headers)).is_success


@pytest.mark.asyncio
async def test_device_approval_is_single_use_and_expires(test_client):
    root = "/api/docker/engine/device"
    first = (await test_client.post(root + "/start")).json()
    code, poll = {"code": first["code"]}, {"device_token": first["device_token"]}
    assert (await test_client.post(root + "/approve", json=code)).status_code in (401, 403)
    assert (await test_client.post(root + "/poll", json=poll)).json() == {"status": "pending"}
    headers = {"X-CSRF-Token": await register_and_get_csrf(test_client, "docker-approval@example.com")}
    assert (await test_client.post(root + "/approve", json=code, headers=headers)).is_success
    assert (await test_client.post(root + "/approve", json=code, headers=headers)).status_code == 404
    result = (await test_client.post(root + "/poll", json=poll)).json()
    assert result["status"] == "approved"
    assert (await test_client.post(root + "/poll", json=poll)).status_code == 404
    key = {"Authorization": "Bearer " + result["token"]}
    snapshot = {"records": [], "version": "27"}
    upload = "/api/docker/engine/snapshot"
    assert (await test_client.post(upload, headers=key, json=snapshot)).is_success
    assert (await test_client.delete("/api/docker/engine", headers=headers)).is_success
    assert (await test_client.post(upload, headers=key, json=snapshot)).status_code == 401
    expired = (await test_client.post(root + "/start")).json()
    async with database.SessionLocal() as db:
        row = await db.scalar(select(DockerPairing).where(DockerPairing.code == expired["code"]))
        row.expires_at = utcnow() - timedelta(seconds=1)
        await db.commit()
    assert (await test_client.post(root + "/approve", json={"code": expired["code"]}, headers=headers)).status_code == 404
