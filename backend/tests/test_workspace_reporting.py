import httpx
import pytest

from tests.conftest import register_and_get_csrf


@pytest.mark.asyncio
async def test_project_scoped_workspace_reports(test_client):
    csrf = await register_and_get_csrf(test_client, "operators@example.com")
    headers = {"X-CSRF-Token": csrf}

    async def save(path, **payload):
        response = await test_client.post("/api/" + path, json=payload, headers=headers)
        assert response.is_success, response.text
        return response.json()

    project = await save("projects", name="North", environment="staging")
    pid = project["id"]
    other = (await save("projects", name="South"))["id"]
    await save("deployments", project_id=pid, version="1.9")
    await save("incidents", project_id=pid, title="Latency spike")
    await save("recovery/policies", project_id=pid, name="Triage", action_type="restart_container")
    decision = await save("recovery/evaluate", project_id=pid)
    approval = await save(f"recovery/actions/{decision['action']['id']}/approve")
    assert approval["status"] == "recorded"
    for cpu in [60, 70, 80, 93]:
        await save("monitoring/metrics", project_id=pid, cpu_percent=cpu, source="operator")
    await save(f"ai/analyze/latest/{pid}")
    assert (await save(f"ai/predict/{pid}"))["generated"] == 1
    await save("cost/estimate", project_id=pid, allocated_vcpu=1, allocated_memory_gb=2)
    report = {"Results": [{"Target": "image", "Vulnerabilities": [
        {"VulnerabilityID": "TEST-001", "Severity": "HIGH", "PkgName": "example"}
    ]}]}
    for _ in range(2):
        await save("security/scans", project_id=pid, target="image", scanner="trivy", trivy_report=report)
    invalid = await test_client.post("/api/security/scans", headers=headers, json={
        "project_id": pid, "target": "image", "scanner": "trivy", "trivy_report": {}
    })
    assert invalid.status_code == 422
    assert (await test_client.post(f"/api/ai/analyze/latest/{other}", headers=headers)).status_code == 422

    paths = ["deployments", "monitoring/metrics", "monitoring/alerts", "recovery/policies",
             "recovery/actions", "incidents", "security/scans", "ai/anomalies", "ai/predictions", "cost/reports"]
    data = {}
    for path in paths:
        populated = await test_client.get(f"/api/{path}?project_id={pid}")
        assert populated.status_code == 200, populated.text
        data[path] = populated.json()
        assert data[path] and all(r["project_id"] == pid for r in data[path])
        assert (await test_client.get(f"/api/{path}?project_id={other}")).json() == []
    assert data["ai/anomalies"][0]["metrics_snapshot"]["source"] == "operator"
    assert data["monitoring/metrics"][0]["cpu_percent"] == 93
    assert data["cost/reports"][0]["environment"] == "staging"
    assert data["cost/reports"][0]["estimated_monthly_usd"] == 31
    assert data["deployments"][0]["health_status"] == "unknown"
    dashboard = (await test_client.get("/api/dashboard/overview")).json()
    assert dashboard["metrics"]["security_vulnerabilities"] == 1
    assert dashboard["metrics"]["successful_deployments"] == 1
    assert dashboard["metrics"]["running_applications"] == 0
    assert dashboard["metrics"]["active_incidents"] == 1

    test_client.cookies.clear()
    await register_and_get_csrf(test_client, "different@example.com")
    for path in paths + ["infrastructure/status", "pipelines"]:
        assert (await test_client.get(f"/api/{path}?project_id={pid}")).status_code == 404
    assert (await test_client.get(f"/api/reports/vercel/linked/{pid}")).status_code == 404


@pytest.mark.asyncio
async def test_latest_http_result_and_complete_project_directory(test_client, monkeypatch):
    csrf = await register_and_get_csrf(test_client, "checks@example.com")
    headers = {"X-CSRF-Token": csrf}
    ids = []
    for i in range(13):
        response = await test_client.post("/api/projects", headers=headers, json={
            "name": f"Project {i}", "health_url": "https://example.com/health"
        })
        assert response.status_code == 201
        ids.append(response.json()["id"])
    client = httpx.AsyncClient
    codes = iter([200, 404])

    def fake_http(**kwargs):
        return client(transport=httpx.MockTransport(lambda _: httpx.Response(next(codes))), **kwargs)

    monkeypatch.setattr("app.services.health_checks.httpx.AsyncClient", fake_http)
    for expected in [True, False]:
        check = await test_client.post(f"/api/monitoring/probe/{ids[0]}", headers=headers)
        assert check.json()["healthy"] is expected
        overview = (await test_client.get("/api/dashboard/overview")).json()
        assert len(overview["readiness"]) == 13
        assert overview["metrics"]["running_applications"] == int(expected)
        project = next(r for r in overview["readiness"] if r["project_id"] == ids[0])
        assert project["last_probe"]
        status = (await test_client.get(f"/api/infrastructure/status?project_id={ids[0]}")).json()
        assert status["latest_probe"]["http_status"] == check.json()["http_status"]
        assert [p["id"] for p in status["projects"]] == [ids[0]]
