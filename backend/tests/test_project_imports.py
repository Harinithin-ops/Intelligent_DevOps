import httpx
import pytest

from tests.conftest import register_and_get_csrf


@pytest.mark.asyncio
async def test_connect_from_reports(test_client, monkeypatch):
    client = test_client
    base = "/api/reports/links"
    assert (await client.get(base)).status_code == 401
    csrf = await register_and_get_csrf(client, "reports-import@example.com")
    headers = {"X-CSRF-Token": csrf}
    vc = {**headers, "Authorization": "Bearer vercel-test"}
    original = httpx.AsyncClient

    def provider(req):
        if req.url.host == "api.github.com":
            assert "authorization" not in req.headers
            return httpx.Response(200, json={"full_name": "Example/App", "name": "App",
                "default_branch": "trunk", "description": "Original"})
        assert req.url.host == "api.vercel.com"
        assert req.headers["authorization"] == "Bearer vercel-test"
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
    for _ in range(2):
        assert (await client.post(gh, headers=headers)).json()["name"] == "App"
    listing = (await client.get("/api/projects")).json()
    assert listing["total"] == 1
    project = listing["items"][0]
    assert project["repositories"][0]["default_branch"] == "trunk"
    update = await client.patch("/api/projects/" + project["id"], headers=headers,
                                json={"health_url": "https://example.com/status", "name": "My App"})
    assert update.is_success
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
    assert not by_id["three"]["vercel_repository"]
    assert (await client.get(base)).json()["github/example/app"] == "My App"
    client.cookies.clear()
    await register_and_get_csrf(client, "separate@example.com")
    assert (await client.get(base)).json() == {}
