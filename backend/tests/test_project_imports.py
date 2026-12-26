from uuid import UUID

import httpx
import pytest
from cryptography.fernet import Fernet
from sqlalchemy import delete, update

from app.core import database
from app.core.config import get_settings
from app.models.projects import Project, Repository
from app.api.project_imports import production_details
from tests.conftest import register_and_get_csrf


@pytest.mark.asyncio
async def test_connect_from_reports(test_client, monkeypatch):
    client = test_client
    base = "/api/reports/links"
    assert (await client.get(base)).status_code == 401
    csrf = await register_and_get_csrf(client, "reports-import@example.com")
    headers = {"X-CSRF-Token": csrf}
    gh_headers = {**headers, "Authorization": "Bearer github-test"}
    headers["X-GitHub-Authorization"] = "Bearer github-test"
    vc = {**headers, "Authorization": "Bearer vercel-test"}
    original = httpx.AsyncClient

    def provider(req):
        if req.url.host == "api.github.com":
            assert req.headers["authorization"] == "Bearer github-test"
            if req.url.path == "/user":
                return httpx.Response(200, json={"id": 7})
            return httpx.Response(200, json={"id": 123, "permissions": {"push": True}, "full_name": "Example/App", "name": "App", "homepage": "https://example.com",
                "default_branch": "trunk", "description": "Original"})
        assert req.url.host == "api.vercel.com"
        assert req.headers["authorization"] == "Bearer vercel-test"
        if req.url.path == "/v10/projects":
            return httpx.Response(200, json={"projects": []})
        pid = req.url.path.split("/")[-1]
        return httpx.Response(200, json={
            "id": pid, "accountId": "team_test", "name": "site-" + pid, "framework": "nextjs",
            "targets": {"production": {"alias": [pid + ".vercel.app"]}},
            "link": None if pid == "three" else {
                "type": "github", "org": "Example", "repo": "App", "productionBranch": "trunk"},
        })

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: original(transport=httpx.MockTransport(provider), **kw))
    gh = base + "/github/example/app"
    assert (await client.post(gh)).status_code == 403
    assert (await client.post(gh, headers=headers)).status_code == 403
    assert (await client.post(base + "/vercel/one?team=team_test", headers={**gh_headers, "Authorization": "Bearer vercel-test"})).status_code == 403
    for _ in range(2):
        assert (await client.post(gh, headers=gh_headers)).json()["name"] == "App"
    listing = (await client.get("/api/projects")).json()
    assert listing["total"] == 1
    project = listing["items"][0]
    assert project["repositories"][0]["default_branch"] == "trunk"
    assert project["health_url"] == "https://example.com"
    response = await client.patch("/api/projects/" + project["id"], headers=headers,
                                json={"health_url": "https://example.com/status", "name": "My App"})
    assert response.is_success
    manual = await client.post("/api/projects", headers=headers,
                               json={"name": "Manual site", "health_url": "https://three.vercel.app/"})
    assert manual.is_success
    assert (await client.post(base + "/vercel/one?team=other", headers=vc)).status_code == 404
    for pid in ("one", "one", "two", "three"):
        result = await client.post(base + "/vercel/" + pid + "?team=team_test", headers=vc)
        assert result.is_success
    items = (await client.get("/api/projects")).json()["items"]
    assert len(items) == 3
    by_id = {p["vercel_project_id"]: p for p in items}
    assert by_id["one"]["name"] == "My App"
    assert by_id["one"]["health_url"] == "https://example.com/status"
    assert by_id["two"]["health_url"] == "https://two.vercel.app"
    assert by_id["three"]["id"] == manual.json()["id"]
    assert by_id["two"]["vercel_repository"] == "example/app"
    assert by_id["two"]["repositories"][0]["html_url"] == "https://github.com/example/app"
    assert by_id["two"]["repositories"][0]["default_branch"] == "trunk"
    # Reproduce a shared source imported by the previous one-repository schema.
    async with database.SessionLocal() as db:
        pid = UUID(by_id["two"]["id"])
        await db.execute(delete(Repository).where(Repository.project_id == pid))
        await db.execute(update(Project).where(Project.id == pid).values(health_url=None))
        await db.commit()
    monkeypatch.setattr(get_settings(), "vercel_connection_key", Fernet.generate_key().decode())
    assert (await client.put("/api/reports/vercel/connection?team=team_test", headers=vc)).is_success
    assert (await client.post(base + "/repair/" + str(pid), headers={"X-CSRF-Token": csrf})).status_code == 403
    assert (await client.post(base + "/repair/" + str(pid), headers=headers)).json()["updated"]
    repaired = (await client.get("/api/projects")).json()["items"]
    assert len(repaired) == 3
    site = next(p for p in repaired if p["id"] == str(pid))
    assert site["health_url"] == "https://two.vercel.app"
    assert site["repositories"][0]["html_url"] == "https://github.com/example/app"
    assert not by_id["three"]["vercel_repository"]
    assert (await client.get(base)).json()["github/example/app"] == "My App"
    client.cookies.clear()
    await register_and_get_csrf(client, "separate@example.com")
    assert (await client.get(base)).json() == {}


def test_custom_domain_and_deployment_metadata():
    target = {"alias": ["app.example.org"], "url": "preview.vercel.app",
              "meta": {"githubCommitOrg": "example", "githubCommitRepo": "site", "githubCommitRef": "trunk"}}
    data = {"targets": {"production": target}}
    assert production_details(data) == ("example/site", "trunk", "https://app.example.org")
    target["alias"] = ["127.0.0.1"]
    assert production_details(data)[2] == "https://preview.vercel.app"
