from __future__ import annotations

import hashlib
import hmac
import json

import pytest

from tests.conftest import register_and_get_csrf


def _sign(body: bytes, secret: str = "test-webhook-secret-value") -> str:
    return "sha256=" + hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()


@pytest.mark.asyncio
async def test_webhook_signature_rejection(test_client):
    payload = json.dumps({"zen": "test"}).encode("utf-8")

    # Unsigned rejected
    r1 = await test_client.post(
        "/api/webhooks/github",
        content=payload,
        headers={"X-GitHub-Event": "ping", "X-GitHub-Delivery": "deliv-unsigned"},
    )
    assert r1.status_code == 401

    # Wrong signature rejected
    r2 = await test_client.post(
        "/api/webhooks/github",
        content=payload,
        headers={
            "X-GitHub-Event": "ping",
            "X-GitHub-Delivery": "deliv-wrong",
            "X-Hub-Signature-256": _sign(payload, "wrong-secret"),
        },
    )
    assert r2.status_code == 401


@pytest.mark.asyncio
async def test_webhook_idempotency_and_dashboard_activity_flow(github_member, test_client):
    csrf = await register_and_get_csrf(test_client, "hooks@example.com")
    proj = (
        await test_client.post(
            "/api/projects",
            json={"name": "Hotel System"},
            headers={"X-CSRF-Token": csrf, "Authorization": "Bearer member"},
        )
    ).json()
    await test_client.post(
        f"/api/projects/{proj['id']}/repositories",
        json={"full_name": "hari/hotel-app", "html_url": "https://github.com/hari/hotel-app"},
        headers={"X-CSRF-Token": csrf, "Authorization": "Bearer member"},
    )

    push_body = json.dumps(
        {
            "ref": "refs/heads/main",
            "after": "abc123456789",
            "repository": {"id": 123, "full_name": "Hari/Hotel-App"},
            "pusher": {"name": "hari"},
            "commits": [{"id": "abc123456789", "message": "Add health endpoint"}],
            "head_commit": {"message": "Add health endpoint"},
        }
    ).encode("utf-8")

    res = await test_client.post(
        "/api/webhooks/github",
        content=push_body,
        headers={
            "X-GitHub-Event": "push",
            "X-GitHub-Delivery": "deliv-push-1",
            "X-Hub-Signature-256": _sign(push_body),
            "Content-Type": "application/json",
        },
    )
    assert res.status_code == 200
    assert res.json()["duplicate"] is False
    assert res.json()["status"] == "processed"

    # Duplicate delivery is idempotent
    dup = await test_client.post(
        "/api/webhooks/github",
        content=push_body,
        headers={
            "X-GitHub-Event": "push",
            "X-GitHub-Delivery": "deliv-push-1",
            "X-Hub-Signature-256": _sign(push_body),
            "Content-Type": "application/json",
        },
    )
    assert dup.status_code == 200
    assert dup.json()["duplicate"] is True

    # Workflow run webhook creates PipelineRun
    wf_body = json.dumps(
        {
            "action": "completed",
            "repository": {"id": 123, "full_name": "hari/hotel-app"},
            "sender": {"login": "github-actions"},
            "workflow_run": {
                "id": 99,
                "name": "CI Build",
                "head_branch": "main",
                "head_sha": "def987654321",
                "conclusion": "success",
            },
        }
    ).encode("utf-8")
    wf_res = await test_client.post(
        "/api/webhooks/github",
        content=wf_body,
        headers={
            "X-GitHub-Event": "workflow_run",
            "X-GitHub-Delivery": "deliv-wf-1",
            "X-Hub-Signature-256": _sign(wf_body),
        },
    )
    assert wf_res.status_code == 200

    # Events appear in owner-scoped webhook list & dashboard overview
    events = await test_client.get("/api/webhooks/events")
    assert events.status_code == 200
    assert events.json()["total"] == 2

    overview = await test_client.get("/api/dashboard/overview")
    assert overview.status_code == 200
    assert len(overview.json()["recent_activity"]) >= 2

    pipelines = await test_client.get("/api/pipelines")
    assert len(pipelines.json()["runs"]) == 1
    assert pipelines.json()["runs"][0]["status"] == "success"

    # A preserved legacy attachment, a detached repository, or an expired grant
    # cannot authorize the event list, replay, derived runs, or dashboard activity.
    from sqlalchemy import update
    from app.core import database
    from app.models.projects import Repository
    event_id = events.json()["items"][0]["id"]
    async with database.SessionLocal() as db:
        await db.execute(update(Repository).values(access_expires_at=None))
        await db.commit()
    assert (await test_client.get("/api/webhooks/events")).json()["total"] == 0
    replay = await test_client.post(f"/api/webhooks/events/{event_id}/reprocess", headers={"X-CSRF-Token": csrf})
    assert replay.status_code == 404
    assert not (await test_client.get("/api/dashboard/overview")).json()["recent_activity"]
    assert not (await test_client.get("/api/pipelines")).json()["runs"]
    # Reverification preserves the old attachment and unlocks matching signed events.
    attached = await test_client.post(f"/api/projects/{proj['id']}/repositories",
        headers={"X-CSRF-Token": csrf, "Authorization": "Bearer member"},
        json={"full_name": "hari/hotel-app", "html_url": "https://github.com/hari/hotel-app"})
    assert attached.status_code == 201
    assert (await test_client.get("/api/webhooks/events")).json()["total"] == 2
