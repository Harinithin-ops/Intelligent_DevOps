from datetime import datetime, timezone

import httpx
import pytest
from sqlalchemy import select

from app.core import database
from app.core.config import get_settings
from app.models.auth import VercelConnection, User
from app.models.projects import Project, Repository
from app.services import delivery_timeline
from tests.conftest import register_and_get_csrf


@pytest.mark.asyncio
async def test_provider_timeline_and_status_transitions(test_client, monkeypatch):
    headers = {"X-CSRF-Token": await register_and_get_csrf(test_client, "timeline@example.com")}
    project = (await test_client.post("/api/projects", headers=headers, json={"name": "Timeline"})).json()
    async with database.SessionLocal() as db:
        user = await db.scalar(select(User).where(User.email == "timeline@example.com"))
        row = await db.get(Project, __import__("uuid").UUID(project["id"]))
        row.vercel_project_id = "prj_test"
        repo = Repository(project_id=row.id, full_name="owner/app", html_url="https://github.com/owner/app")
        repo.verify_access(42)
        db.add(repo)
        db.add(VercelConnection(user_id=user.id, encrypted_token="test", team="team_test"))
        await db.commit()
    from app.api import reports
    async def token(*args): return "Bearer test"
    async def verified(*args): return {"id": 42}
    async def health(url): return 200, None
    monkeypatch.setattr(reports, "github_authorization", token)
    monkeypatch.setattr(reports, "vercel_authorization", token)
    monkeypatch.setattr(reports, "verified_repository", verified)
    monkeypatch.setattr(delivery_timeline, "fetch_public", health)
    sha = "a" * 40
    state, conclusion, run_id = "queued", None, 12
    original = httpx.AsyncClient
    def provider(request):
        if request.url.host == "api.github.com":
            if request.url.path.endswith("/commits"):
                return httpx.Response(200, json=[{"sha": sha, "commit": {"message": "Test commit",
                    "author": {"date": "2026-01-01T00:00:00Z"}}, "html_url": "https://github.com/owner/app/commit/" + sha}])
            return httpx.Response(200, json={"workflow_runs": [{"id": run_id, "name": "CI", "status": state,
                "conclusion": conclusion, "head_sha": sha, "created_at": "2026-01-01T00:00:00Z",
                "updated_at": "2026-01-01T00:01:00Z", "html_url": f"https://github.com/owner/app/actions/runs/{run_id}"}]})
        return httpx.Response(200, json={"deployments": [{"uid": "dpl_1", "state": "READY",
            "url": "test.vercel.app", "created": 1767225600000, "buildingAt": 1767225600000,
            "ready": 1767225660000, "meta": {"githubCommitSha": sha}}]})
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: original(transport=httpx.MockTransport(provider), **kw))
    from uuid import UUID
    for state, conclusion, run_id, expected in [
        ("queued", None, 12, "queued"), ("in_progress", None, 12, "running"),
        ("completed", "success", 12, "succeeded"), ("completed", "failure", 13, "failed"),
        ("completed", "cancelled", 14, "cancelled"),
    ]:
        async with database.SessionLocal() as db:
            row = await db.get(Project, UUID(project["id"]))
            user = await db.scalar(select(User).where(User.email == "timeline@example.com"))
            assert await delivery_timeline.sync_project(db, row, user) == []
        events = (await test_client.get("/api/delivery/" + project["id"])).json()["events"]
        assert {e["stage"] for e in events} == {"commit", "actions", "deployment", "health"}
        assert next(e for e in events if e["key"] == f"github-run:{run_id}")["status"] == expected
        assert next(e for e in events if e["stage"] == "health")["deployment_id"] == "dpl_1"
        assert all(e["commit_sha"] == sha for e in events)
    assert (await test_client.post("/api/delivery/scheduled")).status_code == 401
    monkeypatch.setattr(get_settings(), "uptime_scheduler_secret", "x" * 32)
    assert (await test_client.post("/api/delivery/scheduled", headers={"Authorization": "Bearer " + "x" * 32})).is_success
