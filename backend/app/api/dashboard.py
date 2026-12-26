from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import case, desc, literal, func, select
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
from app.api.webhooks import verified_events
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
            "attention": [],
            "recent_activity": [],
            "readiness": [],
            "demo_data": False,
        }

    repos = (
        await db.execute(select(Repository).where(Repository.project_id.in_(project_ids)))
    ).scalars().all()

    deployment_counts = dict((await db.execute(
        select(Deployment.status, func.count(Deployment.id))
        .where(Deployment.project_id.in_(project_ids)).group_by(Deployment.status)
    )).all())
    successful_deploys = deployment_counts.get("succeeded", 0)
    failed_deploys = deployment_counts.get("failed", 0)
    metrics_rows = (
        await db.execute(
            select(InfrastructureMetric)
            .where(InfrastructureMetric.project_id.in_(project_ids))
            .order_by(InfrastructureMetric.recorded_at.desc())
            .limit(40)
        )
    ).scalars().all()
    metrics_rows = list(reversed(metrics_rows))
    ranked = select(
        InfrastructureMetric.id,
        func.row_number().over(partition_by=InfrastructureMetric.project_id,
                               order_by=InfrastructureMetric.recorded_at.desc()).label("rn"),
    ).where(InfrastructureMetric.project_id.in_(project_ids),
            InfrastructureMetric.source == "http_probe").subquery()
    probes = (await db.scalars(select(InfrastructureMetric).join(
        ranked, ranked.c.id == InfrastructureMetric.id).where(ranked.c.rn == 1))).all()
    latest_probe_by_project = {m.project_id: m for m in probes}
    running_applications = sum(1 for m in probes if 200 <= (m.http_status or 0) < 300)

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
    latest_scans = select(
        SecurityScan.id, func.row_number().over(
            partition_by=(SecurityScan.project_id, SecurityScan.scanner, SecurityScan.target),
            order_by=SecurityScan.scanned_at.desc()).label("rn")
    ).where(SecurityScan.project_id.in_(project_ids)).subquery()
    vuln_total = await db.scalar(select(func.sum(
        SecurityScan.critical_count + SecurityScan.high_count + SecurityScan.medium_count + SecurityScan.low_count
    )).join(latest_scans, SecurityScan.id == latest_scans.c.id).where(latest_scans.c.rn == 1)) or 0

    webhook_events = (
        await db.execute(
            select(WebhookEvent).where(verified_events(project_ids)).order_by(desc(WebhookEvent.received_at)).limit(12)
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
                "project_id": str(ev.project_id) if ev.project_id in project_ids else None,
                "title": f"{ev.event_type} · {ev.repository or 'unlinked repo'}",
                "detail": ev.summary or f"GitHub {ev.event_type} delivery",
                "actor": ev.actor,
                "branch": ev.branch,
                "status": ev.status,
                "timestamp": ev.received_at,
            }
        )
    alerts = select(Alert.project_id, Alert.message.label("title"), Alert.severity,
                    Alert.triggered_at.label("time")).where(Alert.project_id.in_(project_ids), Alert.status == "open")
    incidents = select(Incident.project_id, Incident.title, Incident.severity, Incident.detected_at).where(
        Incident.project_id.in_(project_ids), Incident.status != "resolved")
    issues = alerts.add_columns(literal("alert").label("kind")).union_all(
        incidents.add_columns(literal("incident"))).subquery()
    priority = case({"critical": 0, "high": 1, "warning": 2, "medium": 2, "low": 3},
                    value=issues.c.severity, else_=4)
    attention = (await db.execute(select(issues).order_by(priority, issues.c.time.desc()).limit(10))).mappings().all()
    project_names = {p.id: p.name for p in projects}
    for run in recent_runs:
        activity.append(
            {
                "id": str(run.id),
                "kind": "pipeline",
                "project_id": str(run.project_id),
                "title": f"{project_names[run.project_id]} · {run.branch}",
                "detail": f"Pipeline run · {run.trigger_source}",
                "actor": run.trigger_source,
                "branch": run.branch,
                "status": run.status,
                "timestamp": run.started_at,
            }
        )
    activity.sort(key=lambda item: item["timestamp"].timestamp(), reverse=True)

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

    telemetry_sources = (await db.execute(
        select(InfrastructureMetric.project_id, InfrastructureMetric.source)
        .where(InfrastructureMetric.project_id.in_(project_ids)).distinct()
    )).all()
    telemetry_by_project: dict = {}
    for pid, source in telemetry_sources:
        telemetry_by_project.setdefault(pid, set()).add(source)

    readiness = []
    for p in projects:
        repository_ready = repo_count_map.get(p.id, 0) > 0
        health_configured = bool(p.health_url)
        latest_probe = latest_probe_by_project.get(p.id)
        probe_ready = bool(latest_probe and 200 <= (latest_probe.http_status or 0) < 300)
        project_metrics = telemetry_by_project.get(p.id, [])
        has_telemetry = bool(project_metrics)
        demo_telemetry = set(project_metrics) == {"demo-sample"}
        checks = [
            {
                "label": "GitHub repository",
                "status": "ready" if repository_ready else "pending",
                "detail": f"{repo_count_map[p.id]} connected" if repository_ready else "Connect the project repository to enable deployment tracking",
            },
            {
                "label": "Health endpoint",
                "status": "ready" if health_configured else "pending",
                "detail": p.health_url or "Add a public HTTP health URL in Projects",
            },
            {
                "label": "Latest HTTP probe",
                "status": "ready" if probe_ready else "failed" if latest_probe else "pending",
                "detail": (f"HTTP {latest_probe.http_status}" if latest_probe.http_status else "No HTTP response") if latest_probe else "Run a health probe from Live Monitoring",
            },
            {
                "label": "Telemetry",
                "status": "sample" if demo_telemetry else "ready" if has_telemetry else "pending",
                "detail": "Demo sample telemetry (replace with a live host/agent source)" if demo_telemetry else "Measurements recorded" if has_telemetry else "Record a sample in Infrastructure or run a health check",
            },
        ]
        readiness.append({
            "project_id": str(p.id),
            "name": p.name,
            "environment": p.environment,
            "repositories": repo_count_map.get(p.id, 0),
            "health_url": p.health_url,
            "last_probe": latest_probe.recorded_at if latest_probe else None,
            "latency_ms": latest_probe.response_time_ms if latest_probe and latest_probe.http_status else None,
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
        "attention": [dict(issue) for issue in attention],
        "recent_activity": activity[:12],
        "readiness": readiness,
    }
