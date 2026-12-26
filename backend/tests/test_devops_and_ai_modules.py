from __future__ import annotations

import json

import httpx
import pytest

from app.core.config import get_settings
from tests.conftest import register_and_get_csrf


@pytest.mark.asyncio
async def test_production_health_probe_requires_approval_and_stops_at_redirect(test_client, monkeypatch):
    target_url = "https://status.example.com/health"
    csrf = await register_and_get_csrf(test_client, "monitoring@example.com")
    headers = {"X-CSRF-Token": csrf}
    project = await test_client.post(
        "/api/projects",
        json={"name": "Monitored service", "health_url": target_url},
        headers=headers,
    )
    assert project.status_code == 201
    probe_path = f"/api/monitoring/probe/{project.json()['id']}"

    requests = []
    original_client = httpx.AsyncClient

    def handle_probe(request):
        requests.append(str(request.url))
        return httpx.Response(302, headers={"Location": "https://status.example.com/elsewhere"})

    def probe_client(**kwargs):
        return original_client(transport=httpx.MockTransport(handle_probe), **kwargs)

    monkeypatch.setattr("app.services.health_checks.httpx.AsyncClient", probe_client)
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("HEALTH_PROBE_ALLOWED_URLS", "")
    get_settings.cache_clear()

    blocked = await test_client.post(probe_path, headers=headers)
    assert blocked.status_code == 422
    assert requests == []

    monkeypatch.setenv("HEALTH_PROBE_ALLOWED_URLS", target_url)
    get_settings.cache_clear()
    redirected = await test_client.post(probe_path, headers=headers)
    assert redirected.status_code == 200
    assert redirected.json()["http_status"] == 302
    assert redirected.json()["healthy"] is False
    assert requests == [target_url]


@pytest.mark.asyncio
async def test_pipelines_deployments_rollback_ai_self_healing_security_and_cost(github_member, test_client, monkeypatch):
    csrf = await register_and_get_csrf(test_client, "ops@example.com")
    headers = {"X-CSRF-Token": csrf}

    proj = (
        await test_client.post(
            "/api/projects",
            json={"name": "Hotel Staging", "environment": "staging"},
            headers=headers,
        )
    ).json()
    pid = proj["id"]

    # 1. Pipeline + Run + Retry
    repo = (await test_client.post(
        f"/api/projects/{pid}/repositories", headers={**headers, "Authorization": "Bearer member"},
        json={"full_name": "hari/hotel-app", "html_url": "https://github.com/hari/hotel-app"},
    )).json()
    original_post = httpx.AsyncClient.post
    ids = iter([41, 42])

    async def fake_post(client, url, **kwargs):
        if str(url).startswith("https://api.github.com"):
            assert url.endswith("/repos/hari/hotel-app/actions/workflows/ci-cd.yml/dispatches")
            assert kwargs["json"] == {"ref": "main"}
            assert kwargs["headers"]["Authorization"] == "Bearer test"
            return httpx.Response(200, json={"workflow_run_id": next(ids)})
        return await original_post(client, url, **kwargs)

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)
    pipe = (
        await test_client.post(
            "/api/pipelines",
            json={"project_id": pid, "name": "Build & Scan", "repository_id": repo["id"]},
            headers=headers,
        )
    ).json()
    assert (await test_client.post(f"/api/pipelines/{pipe['id']}/runs", json={}, headers=headers)).status_code == 400
    headers["Authorization"] = "Bearer test"
    run1 = (
        await test_client.post(
            f"/api/pipelines/{pipe['id']}/runs",
            json={"branch": "main"},
            headers=headers,
        )
    ).json()
    retry = await test_client.post(f"/api/pipelines/runs/{run1['id']}/retry", headers=headers)
    assert retry.status_code == 201
    assert run1["github_url"].endswith("/runs/41")
    assert retry.json()["github_url"].endswith("/runs/42")
    del headers["Authorization"]

    from tests.test_webhooks_and_activity import _sign
    for state in ("in_progress", "completed", "requested"):
        body = json.dumps({
            "action": state, "repository": {"id": 123, "full_name": "hari/hotel-app"},
            "workflow_run": {"id": 42, "head_branch": "main", "status": state,
                             "conclusion": "success" if state == "completed" else None},
        }).encode()
        result = await test_client.post("/api/webhooks/github", content=body, headers={
            "X-GitHub-Event": "workflow_run", "X-GitHub-Delivery": state,
            "X-Hub-Signature-256": _sign(body),
        })
        assert result.status_code == 200
    listing = (await test_client.get("/api/pipelines")).json()
    assert len(listing["runs"]) == 2
    assert listing["runs"][0]["id"] == retry.json()["id"]
    assert listing["runs"][0]["status"] == "success"
    assert listing["runs"][0]["trigger_source"] == "retry"

    # 2. Deployments + Rollback
    d1 = (
        await test_client.post(
            "/api/deployments",
            json={"project_id": pid, "version": "v1.0.0", "strategy": "rolling"},
            headers=headers,
        )
    ).json()
    d2 = (
        await test_client.post(
            "/api/deployments",
            json={"project_id": pid, "version": "v1.1.0", "strategy": "canary", "traffic_percent": 10},
            headers=headers,
        )
    ).json()
    rb = await test_client.post(f"/api/deployments/{d2['id']}/rollback", headers=headers)
    assert rb.status_code == 201
    assert rb.json()["version"] == d1["version"]

    # 3. Telemetry ingestion (rising memory trend) + high CPU alert + IsolationForest + Failure prediction
    for idx, mem in enumerate([45.0, 54.0, 63.0, 72.0, 88.0]):
        ing = await test_client.post(
            "/api/monitoring/metrics",
            json={
                "project_id": pid,
                "cpu_percent": 90.0 if idx == 4 else 35.0,
                "memory_percent": mem,
                "response_time_ms": 140.0 + idx * 20.0,
            },
            headers=headers,
        )
        assert ing.status_code == 201

    alerts = (await test_client.get("/api/monitoring/alerts")).json()
    assert len(alerts) >= 2

    anomaly = (
        await test_client.post(
            "/api/ai/analyze",
            json={
                "project_id": pid,
                "cpu_percent": 99.0,
                "memory_percent": 98.0,
                "error_rate": 25.0,
                "response_time_ms": 4500.0,
                "restart_count": 6,
            },
            headers=headers,
        )
    ).json()
    assert anomaly["status"] == "anomalous"

    preds = (await test_client.post(f"/api/ai/predict/{pid}", headers=headers)).json()
    assert preds["generated"] >= 1

    # 4. Grounded Assistant
    ans = (
        await test_client.post(
            "/api/ai/assistant",
            json={"project_id": pid, "question": "Why is CPU utilization high?"},
            headers=headers,
        )
    ).json()
    assert "CPU" in ans["answer"]

    # 5. Self-healing policy with manual approval + cooldown
    await test_client.post(
        "/api/recovery/policies",
        json={
            "project_id": pid,
            "name": "Rollback on failure",
            "trigger_condition": "health_check_failed",
            "action_type": "rollback_deployment",
            "cooldown_seconds": 300,
            "max_retries": 2,
            "requires_approval": True,
        },
        headers=headers,
    )
    eval1 = (
        await test_client.post(
            "/api/recovery/evaluate",
            json={"project_id": pid, "trigger_condition": "health_check_failed", "reason": "502 errors"},
            headers=headers,
        )
    ).json()
    assert eval1["decision"] == "pending_approval"

    approve = await test_client.post(
        f"/api/recovery/actions/{eval1['action']['id']}/approve",
        headers=headers,
    )
    assert approve.status_code == 200
    assert approve.json()["status"] == "executed"

    # Immediate re-evaluation blocked by cooldown
    eval2 = (
        await test_client.post(
            "/api/recovery/evaluate",
            json={"project_id": pid, "trigger_condition": "health_check_failed", "reason": "Repeat"},
            headers=headers,
        )
    ).json()
    assert eval2["decision"] == "cooldown_active"

    # 6. Security scan with Trivy JSON critical finding blocks policy
    scan = (
        await test_client.post(
            "/api/security/scans",
            json={
                "project_id": pid,
                "scanner": "trivy",
                "target": "hotel-backend:test",
                "trivy_report": {
                    "Results": [
                        {
                            "Vulnerabilities": [
                                {
                                    "VulnerabilityID": "CVE-2025-0001",
                                    "PkgName": "openssl",
                                    "InstalledVersion": "3.0.0",
                                    "FixedVersion": "3.0.15",
                                    "Severity": "CRITICAL",
                                    "Title": "Critical TLS issue",
                                }
                            ]
                        }
                    ]
                },
            },
            headers=headers,
        )
    ).json()
    assert scan["policy_passed"] is False
    assert scan["critical_count"] == 1

    # 7. Incidents & Cost estimate
    inc = (
        await test_client.post(
            "/api/incidents",
            json={"project_id": pid, "title": "Staging spike", "severity": "high"},
            headers=headers,
        )
    ).json()
    resolved = await test_client.post(
        f"/api/incidents/{inc['id']}/resolve",
        json={"resolution_notes": "Scaled replicas and verified recovery"},
        headers=headers,
    )
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "resolved"

    cost = (
        await test_client.post(
            "/api/cost/estimate",
            json={"project_id": pid, "allocated_vcpu": 2.0, "allocated_memory_gb": 4.0},
            headers=headers,
        )
    ).json()
    assert cost["is_estimate"] is True
    assert cost["estimated_monthly_usd"] > 0
