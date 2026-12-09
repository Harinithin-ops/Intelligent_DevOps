from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db
from app.core.config import get_settings
from app.core.database import check_database_health
from app.models.auth import User
from app.models.devops import (
    Alert,
    Deployment,
    Incident,
    InfrastructureMetric,
    PipelineRun,
    Prediction,
    SecurityScan,
)
from app.models.projects import Project, Repository, WebhookEvent

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("/overview")
async def dashboard_overview(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    cfg = get_settings()
    db_ok = await check_database_health()

    projects = (
        await db.execute(select(Project).where(Project.owner_id == user.id).order_by(Project.created_at.desc()))
    ).scalars().all()
    project_ids = [p.id for p in projects]

    if not project_ids:
        return {
            "environment": f"{cfg.app_env} environment",
            "services": {"api": "ok", "database": "ok" if db_ok else "unavailable", "monitoring": "not_configured"},
            "metrics": {
                "projects": 0,
                "running_applications": 0,
                "successful_deployments": 0,
                "failed_deployments": 0,
                "active_incidents": 0,
                "security_vulnerabilities": 0,
                "failure_predictions": 0,
                "open_alerts": 0,
            },
            "series": {"cpu": [], "memory": [], "network": [], "deployments": [], "response_time": []},
            "recent_activity": [],
            "readiness": [],
            "demo_data": False,
        }

    repos = (
        await db.execute(select(Repository).where(Repository.project_id.in_(project_ids)))
    ).scalars().all()
    repo_names = [r.full_name.lower() for r in repos]

    deployments = (
        await db.execute(
            select(Deployment).where(Deployment.project_id.in_(project_ids)).order_by(desc(Deployment.created_at)).limit(50)
        )
    ).scalars().all()
    successful_deploys = sum(1 for d in deployments if d.status == "succeeded")
    failed_deploys = sum(1 for d in deployments if d.status == "failed")
    healthy_apps = len({d.project_id for d in deployments if d.status == "succeeded" and d.health_status == "healthy"})
    # Also count projects whose latest HTTP probe succeeded
    metrics_rows = (
        await db.execute(
            select(InfrastructureMetric)
            .where(InfrastructureMetric.project_id.in_(project_ids))
            .order_by(InfrastructureMetric.recorded_at.asc())
            .limit(40)
        )
    ).scalars().all()
    probed_healthy = {
        m.project_id for m in metrics_rows if m.http_status is not None and m.http_status < 500
    }
    running_applications = len(probed_healthy | ({d.project_id for d in deployments if d.health_status == "healthy"}))

    open_incidents = (
        await db.execute(
            select(func.count(Incident.id)).where(Incident.project_id.in_(project_ids), Incident.status != "resolved")
        )
    ).scalar_one()
    open_alerts = (
        await db.execute(
            select(func.count(Alert.id)).where(Alert.project_id.in_(project_ids), Alert.status == "open")
        )
    ).scalar_one()
    open_predictions = (
        await db.execute(select(func.count(Prediction.id)).where(Prediction.project_id.in_(project_ids)))
    ).scalar_one()
    scans = (
        await db.execute(
            select(SecurityScan).where(SecurityScan.project_id.in_(project_ids)).order_by(desc(SecurityScan.scanned_at)).limit(20)
        )
    ).scalars().all()
    vuln_total = sum(s.critical_count + s.high_count + s.medium_count + s.low_count for s in scans)

    event_filters = [WebhookEvent.project_id.in_(project_ids)]
    if repo_names:
        event_filters.append(func.lower(WebhookEvent.repository).in_(repo_names))
    webhook_events = (
        await db.execute(
            select(WebhookEvent).where(or_(*event_filters)).order_by(desc(WebhookEvent.received_at)).limit(12)
        )
    ).scalars().all()

    recent_runs = (
        await db.execute(
            select(PipelineRun).where(PipelineRun.project_id.in_(project_ids)).order_by(desc(PipelineRun.started_at)).limit(8)
        )
    ).scalars().all()

    activity: list[dict] = []
    for ev in webhook_events:
        activity.append(
            {
                "id": str(ev.id),
                "kind": "webhook",
                "title": f"{ev.event_type} · {ev.repository or 'unlinked repo'}",
                "detail": ev.summary or f"GitHub {ev.event_type} delivery",
                "actor": ev.actor,
                "branch": ev.branch,
                "status": ev.status,
                "timestamp": ev.received_at,
            }
        )
    for run in recent_runs:
        activity.append(
            {
                "id": str(run.id),
                "kind": "pipeline",
                "title": f"Pipeline run · {run.branch}",
                "detail": f"Status: {run.status} (tests: {run.test_status}, security: {run.security_status})",
                "actor": run.trigger_source,
                "branch": run.branch,
                "status": run.status,
                "timestamp": run.started_at,
            }
        )
    activity.sort(key=lambda item: item["timestamp"], reverse=True)

    cpu_series = [
        {"timestamp": m.recorded_at.strftime("%H:%M:%S"), "value": m.cpu_percent}
        for m in metrics_rows
        if m.cpu_percent is not None
    ]
    mem_series = [
        {"timestamp": m.recorded_at.strftime("%H:%M:%S"), "value": m.memory_percent}
        for m in metrics_rows
        if m.memory_percent is not None
    ]
    net_series = [
        {"timestamp": m.recorded_at.strftime("%H:%M:%S"), "value": m.network_kbps}
        for m in metrics_rows
        if m.network_kbps is not None
    ]
    rt_series = [
        {"timestamp": m.recorded_at.strftime("%H:%M:%S"), "value": m.response_time_ms}
        for m in metrics_rows
        if m.response_time_ms is not None
    ]

    repo_count_map: dict = {}
    for r in repos:
        repo_count_map[r.project_id] = repo_count_map.get(r.project_id, 0) + 1

    latest_probe_by_project = {}
    telemetry_by_project = {}
    for metric in metrics_rows:
        telemetry_by_project.setdefault(metric.project_id, []).append(metric)
        if metric.source == "http_probe" and metric.http_status is not None:
            latest_probe_by_project[metric.project_id] = metric

    readiness = []
    for p in projects[:6]:
        repository_ready = repo_count_map.get(p.id, 0) > 0
        health_configured = bool(p.health_url)
        latest_probe = latest_probe_by_project.get(p.id)
        probe_ready = bool(latest_probe and latest_probe.http_status is not None and latest_probe.http_status < 500)
        project_metrics = telemetry_by_project.get(p.id, [])
        has_telemetry = bool(project_metrics)
        demo_telemetry = any(m.source == "demo-sample" for m in project_metrics)
        checks = [
            {
                "label": "GitHub repository",
                "status": "ready" if repository_ready else "pending",
                "detail": f"{repo_count_map.get(p.id, 0)} repository(ies) connected" if repository_ready else "Connect the project repository to enable deployment tracking",
            },
            {
                "label": "Health endpoint",
                "status": "ready" if health_configured else "pending",
                "detail": p.health_url or "Add a public HTTP health URL in Projects",
            },
            {
                "label": "Latest HTTP probe",
                "status": "ready" if probe_ready else "failed" if latest_probe else "pending",
                "detail": f"HTTP {latest_probe.http_status}" if latest_probe else "Run a health probe from Live Monitoring",
            },
            {
                "label": "Telemetry",
                "status": "sample" if demo_telemetry else "ready" if has_telemetry else "pending",
                "detail": "Demo sample telemetry (replace with a live host/agent source)" if demo_telemetry else "Metrics are being recorded" if has_telemetry else "Ingest telemetry from Live Monitoring",
            },
        ]
        readiness.append({
            "project_id": str(p.id),
            "name": p.name,
            "environment": p.environment,
            "repositories": repo_count_map.get(p.id, 0),
            "health_url": p.health_url,
            "ready": all(check["status"] == "ready" for check in checks[:3]),
            "checks": checks,
        })

    return {
        "environment": f"{cfg.app_env} environment",
        "services": {
            "api": "ok",
            "database": "ok" if db_ok else "unavailable",
            "monitoring": "active" if metrics_rows else "not_configured",
        },
        "metrics": {
            "projects": len(projects),
            "running_applications": running_applications,
            "successful_deployments": successful_deploys,
            "failed_deployments": failed_deploys,
            "active_incidents": int(open_incidents),
            "security_vulnerabilities": int(vuln_total),
            "failure_predictions": int(open_predictions),
            "open_alerts": int(open_alerts),
        },
        "series": {
            "cpu": cpu_series,
            "memory": mem_series,
            "network": net_series,
            "deployments": [],
            "response_time": rt_series,
        },
        "demo_data": any(m.source == "demo-sample" for m in metrics_rows),
        "recent_activity": activity[:12],
        "readiness": readiness,
    }
