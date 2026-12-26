from __future__ import annotations

import pytest

from tests.conftest import register_and_get_csrf


@pytest.mark.asyncio
async def test_project_crud_owner_isolation_and_pagination(test_client):
    csrf_a = await register_and_get_csrf(test_client, "ownera@example.com")

    created_ids = []
    for i in range(3):
        res = await test_client.post(
            "/api/projects",
            json={"name": f"Service {i}", "description": "Desc", "health_url": "https://kavithahotel.vercel.app/"},
            headers={"X-CSRF-Token": csrf_a},
        )
        assert res.status_code == 201
        created_ids.append(res.json()["id"])

    # Pagination
    page1 = await test_client.get("/api/projects?limit=2&offset=0")
    assert page1.status_code == 200
    assert page1.json()["total"] == 3
    assert len(page1.json()["items"]) == 2

    # Update project
    upd = await test_client.patch(
        f"/api/projects/{created_ids[0]}",
        json={"name": "Hotel Ordering App", "environment": "production-monitor"},
        headers={"X-CSRF-Token": csrf_a},
    )
    assert upd.status_code == 200
    assert upd.json()["name"] == "Hotel Ordering App"

    # Switch to User B and verify owner isolation
    test_client.cookies.clear()
    csrf_b = await register_and_get_csrf(test_client, "ownerb@example.com")
    list_b = await test_client.get("/api/projects")
    assert list_b.json()["total"] == 0

    patch_b = await test_client.patch(
        f"/api/projects/{created_ids[0]}",
        json={"name": "Hijacked"},
        headers={"X-CSRF-Token": csrf_b},
    )
    assert patch_b.status_code == 404

    del_b = await test_client.delete(
        f"/api/projects/{created_ids[0]}",
        headers={"X-CSRF-Token": csrf_b},
    )
    assert del_b.status_code == 404


@pytest.mark.asyncio
async def test_repository_validation_normalization_and_conflicts(github_member, test_client):
    csrf = await register_and_get_csrf(test_client, "repos@example.com")
    proj = (
        await test_client.post(
            "/api/projects",
            json={"name": "Hotel App"},
            headers={"X-CSRF-Token": csrf, "Authorization": "Bearer member"},
        )
    ).json()

    # Mismatched URL and full_name rejected
    bad = await test_client.post(
        f"/api/projects/{proj['id']}/repositories",
        json={"full_name": "org/repo-a", "html_url": "https://github.com/org/repo-b"},
        headers={"X-CSRF-Token": csrf, "Authorization": "Bearer member"},
    )
    assert bad.status_code == 422

    denied = await test_client.post(f"/api/projects/{proj['id']}/repositories",
        json={"full_name": "org/repo", "html_url": "https://github.com/org/repo"}, headers={"X-CSRF-Token": csrf})
    assert denied.status_code == 403

    # Normalized .git and mixed case
    ok = await test_client.post(
        f"/api/projects/{proj['id']}/repositories",
        json={"full_name": "MyOrg/Hotel-App.git", "html_url": "https://github.com/MyOrg/Hotel-App/"},
        headers={"X-CSRF-Token": csrf, "Authorization": "Bearer member"},
    )
    assert ok.status_code == 201
    repo = ok.json()
    assert repo["full_name"] == "myorg/hotel-app"
    assert repo["html_url"] == "https://github.com/myorg/hotel-app"

    # Duplicate conflict returns 409
    dup = await test_client.post(
        f"/api/projects/{proj['id']}/repositories",
        json={"full_name": "myorg/hotel-app", "html_url": "https://github.com/myorg/hotel-app"},
        headers={"X-CSRF-Token": csrf, "Authorization": "Bearer member"},
    )
    assert dup.status_code == 409

    # Detach repository & delete project
    detach = await test_client.delete(
        f"/api/projects/{proj['id']}/repositories/{repo['id']}",
        headers={"X-CSRF-Token": csrf, "Authorization": "Bearer member"},
    )
    assert detach.status_code == 204
    delete_proj = await test_client.delete(
        f"/api/projects/{proj['id']}",
        headers={"X-CSRF-Token": csrf, "Authorization": "Bearer member"},
    )
    assert delete_proj.status_code == 204


@pytest.mark.asyncio
async def test_public_read_access_and_mismatched_identity_are_insufficient(monkeypatch):
    from types import SimpleNamespace
    from fastapi import HTTPException
    import httpx
    from app.api import reports

    def remote(req):
        if req.url.path == "/user":
            return httpx.Response(200, json={"id": 7})
        return httpx.Response(200, json={"id": 123, "full_name": "org/site", "private": False,
                                        "permissions": {"pull": True}})
    monkeypatch.setattr(reports, "client", lambda origin, auth: httpx.AsyncClient(
        base_url=origin, transport=httpx.MockTransport(remote)))
    for identity in (None, "8"):
        with pytest.raises(HTTPException) as error:
            await reports.verified_repository("org/site", "Bearer test", SimpleNamespace(github_user_id=identity))
        assert error.value.status_code == 403
