import json

import httpx
import pytest

from tests.conftest import register_and_get_csrf


@pytest.mark.asyncio
async def test_reports(test_client, monkeypatch):
    root = "/api/reports/"
    assert (await test_client.get(root + "repositories")).status_code == 401
    await register_and_get_csrf(test_client, "reports@example.com")
    gh = {"Authorization": "Bearer github-example"}
    vc = {"Authorization": "Bearer vercel-example"}
    original = httpx.AsyncClient

    def provider(req):
        path = req.url.path
        if req.url.host == "api.github.com":
            if path == "/users/example/repos":
                assert "authorization" not in req.headers
                return httpx.Response(200, json=[{"id": 12, "full_name": "example/app", "owner": {"email": "private"}}])
            assert req.headers["authorization"] == gh["Authorization"]
            if path == "/user/repos":
                assert req.url.params["page"] == "2"
                return httpx.Response(200, json=[])
            if path == "/repos/example/app/actions/runs":
                return httpx.Response(200, json={"workflow_runs": [{
                    "name": "Build", "display_title": "Update", "head_branch": "main",
                    "created_at": "2026-01-01", "event": "push", "conclusion": "success",
                    "html_url": "https://github.com/example/app/actions/runs/3",
                }]})
            return httpx.Response(403, json={"message": "private"})
        assert req.url.host == "api.vercel.com"
        assert req.headers["authorization"] == vc["Authorization"]
        if path == "/v10/projects":
            if "repoId" not in req.url.params:
                assert req.url.params["slug"] == "demo"
                link = {"type": "github", "org": "example", "repo": "app"}
                if "from" not in req.url.params:
                    return httpx.Response(200, json={"projects": [
                        {"id": "prj_a", "link": link, "env": ["private"]},
                        {"id": "prj_b", "link": link},
                    ], "pagination": {"next": 123}})
                assert req.url.params["from"] == "123"
                return httpx.Response(200, json={"projects": [
                    {"id": "prj_b", "link": link}, {"id": "prj_c", "link": None},
                ], "pagination": {"next": None}})
            assert req.url.params["repoId"] == "12"
            return httpx.Response(200, json={"projects": [
                {"id": "prj_a", "link": {"type": "github", "repoId": 12}, "env": ["private"]},
                {"id": "prj_b", "link": {"type": "github", "repoId": 13}},
            ]})
        if path == "/v7/deployments":
            return httpx.Response(200, json={"deployments": [{"uid": "dpl_a", "meta": {"private": 1}}],
                                             "pagination": {"next": 123}})
        if path.endswith("/events"):
            if path == "/v1/observability/events":
                body = json.loads(req.content)
                assert body["scope"] == {"ownerId": "team_demo", "projectIds": ["prj_a"]}
                if body["filter"] == 'deploymentId:"dpl_a"':
                    return httpx.Response(403)
                assert body["filter"] == 'deploymentId:"dpl_b"'
                return httpx.Response(200, json={"events": [
                    {"projectId": "prj_a", "deploymentId": "dpl_b", "message": "OK token=private"},
                    {"projectId": "prj_a", "deploymentId": "dpl_a", "message": "private"},
                    {"projectId": "prj_b", "deploymentId": "dpl_b", "message": "private"},
                ]})
            return httpx.Response(200, json=[{"text": "token=private vercel-example"}])
        assert path == "/v1/projects/prj_a/deployments/dpl_a/runtime-logs"
        return httpx.Response(200, text='{"message":"Request completed","responseStatusCode":200}\n')

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: original(transport=httpx.MockTransport(provider), **kw))
    listing = await test_client.get(root + "repositories?account=example")
    assert listing.json()[0]["full_name"] == "example/app"
    assert "private" not in str(listing.json()[0].get("owner"))
    assert "no-store" in listing.headers["cache-control"]
    assert (await test_client.get(root + "repositories?page=2", headers=gh)).json() == []
    assert (await test_client.get(root + "github/example/app/runs", headers=gh)).json()[0]["status"] == "success"
    denied = await test_client.get(root + "github/example/app/pulls", headers=gh)
    assert denied.status_code == 403 and "private" not in denied.text
    path = root + "vercel/projects?repo_id=12"
    assert (await test_client.get(path)).status_code == 400
    projects = await test_client.get(path, headers=vc)
    assert len(projects.json()) == 1 and "private" not in projects.text
    catalog = await test_client.get(root + "vercel/projects?team=demo", headers=vc)
    assert [p["id"] for p in catalog.json()] == ["prj_a", "prj_b", "prj_c"]
    assert catalog.json()[1]["repository"] == "example/app"
    assert "private" not in catalog.text and "vercel-example" not in catalog.text
    query = "?project=prj_a&team=team_demo"
    history = await test_client.get(root + "vercel/deployments" + query, headers=vc)
    assert history.json()["next"] == 123 and "private" not in history.text
    logs = root + "vercel/logs" + query + "&deployment=dpl_a&kind="
    build = await test_client.get(logs + "build", headers=vc)
    assert "redacted" in build.text and "private" not in build.text and "vercel-example" not in build.text
    runtime = await test_client.get(logs + "runtime", headers=vc)
    assert "Request completed" in runtime.text
    assert runtime.json()["source"] == "stream"
    recent = await test_client.get(logs.replace("dpl_a", "dpl_b") + "runtime", headers=vc)
    assert recent.json()["source"] == "recent"
    assert len(recent.json()["lines"]) == 1 and "private" not in recent.text
