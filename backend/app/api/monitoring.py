from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db, get_owned_project, require_csrf
from app.core.config import get_settings
from app.models.auth import DockerFeed, User
from app.models.devops import Alert, InfrastructureMetric, WebsiteCheck
from app.models.projects import Project
from app.schemas.devops import MetricIngest
from app.services.health_checks import evaluate_metric_alerts
from app.services.website_monitor import check_website

router = APIRouter(tags=["monitoring-and-infrastructure"])


@router.get("/api/monitoring/metrics")
async def list_metrics(
    project_id: UUID | None = None,
    limit: int = Query(default=40, ge=1, le=200),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    owned_ids = list((await db.execute(select(Project.id).where(Project.owner_id == user.id))).scalars().all())
    if project_id is not None:
        if project_id not in owned_ids:
            raise HTTPException(status_code=404, detail="Project not found")
        owned_ids = [project_id]
    if not owned_ids:
        return []

    rows = (
        await db.execute(
            select(InfrastructureMetric)
            .where(InfrastructureMetric.project_id.in_(owned_ids))
            .order_by(desc(InfrastructureMetric.recorded_at))
            .limit(limit)
        )
    ).scalars().all()
    return [
        {
            "id": str(m.id),
            "project_id": str(m.project_id),
            "source": m.source,
            "cpu_percent": m.cpu_percent,
            "memory_percent": m.memory_percent,
            "disk_percent": m.disk_percent,
            "network_kbps": m.network_kbps,
            "response_time_ms": m.response_time_ms,
            "error_rate": m.error_rate,
            "restart_count": m.restart_count,
            "http_status": m.http_status,
            "recorded_at": m.recorded_at,
        }
        for m in rows
    ]


@router.post("/api/monitoring/metrics", status_code=201, dependencies=[Depends(require_csrf)])
async def ingest_metric(
    payload: MetricIngest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    project = await get_owned_project(UUID(payload.project_id), user=user, db=db)
    if payload.source == "http_probe":
        raise HTTPException(422, "Use the health check endpoint to record an HTTP probe.")
    metric = InfrastructureMetric(
        project_id=project.id,
        source=payload.source,
        cpu_percent=payload.cpu_percent,
        memory_percent=payload.memory_percent,
        disk_percent=payload.disk_percent,
        network_kbps=payload.network_kbps,
        response_time_ms=payload.response_time_ms,
        error_rate=payload.error_rate,
        restart_count=payload.restart_count,
        recorded_at=datetime.now(timezone.utc),
    )
    db.add(metric)
    alerts = evaluate_metric_alerts(db, metric)
    await db.commit()
    await db.refresh(metric)
    return {
        "id": str(metric.id),
        "project_id": str(metric.project_id),
        "alerts_triggered": len(alerts),
        "recorded_at": metric.recorded_at,
    }


@router.post("/api/monitoring/probe/{project_id}", dependencies=[Depends(require_csrf)])
async def run_health_probe(
    project: Project = Depends(get_owned_project),
    db: AsyncSession = Depends(get_db),
):
    try:
        row = await check_website(db, project.id)
        return {"healthy": row.healthy, "http_status": row.http_status,
                "response_time_ms": row.response_time_ms, "recorded_at": row.checked_at}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.post("/api/monitoring/scheduled")
async def scheduled_checks(authorization: str = Header(""), db: AsyncSession = Depends(get_db)):
    configured = get_settings().uptime_scheduler_secret
    if len(configured) < 32 or not secrets.compare_digest(authorization, "Bearer " + configured):
        raise HTTPException(401, "Scheduler authentication required.")
    ids = (await db.scalars(select(Project.id).where(Project.health_url.is_not(None)))).all()
    checked = skipped = 0
    for project_id in ids:
        try:
            result = await check_website(db, project_id, scheduled=True)
            if result is None:
                skipped += 1
            else:
                checked += 1
        except ValueError:
            await db.rollback()
            skipped += 1
    return {"checked": checked, "skipped": skipped}


@router.get("/api/monitoring/history/{project_id}")
async def website_history(project_id: UUID, days: int = Query(1, ge=1, le=30),
                          user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    if days not in (1, 7, 30):
        raise HTTPException(422, "Choose 1, 7 or 30 days.")
    await get_owned_project(project_id, user=user, db=db)
    rows = (await db.scalars(select(WebsiteCheck).where(
        WebsiteCheck.project_id == project_id,
        WebsiteCheck.checked_at >= datetime.now(timezone.utc) - timedelta(days=days)
    ).order_by(WebsiteCheck.checked_at))).all()
    count = len(rows)
    return {"days": days, "retention_days": 30,
            "uptime_percent": round(100 * sum(r.healthy for r in rows) / count, 2) if count else None,
            "average_ms": round(sum(r.response_time_ms for r in rows) / count, 2) if count else None,
            "checks": [{"checked_at": r.checked_at, "http_status": r.http_status, "healthy": r.healthy,
                        "response_time_ms": r.response_time_ms, "tls_expires_at": r.tls_expires_at,
                        "error": r.error} for r in rows]}


@router.get("/api/monitoring/alerts")
async def list_alerts(
    project_id: UUID | None = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    owned_ids = list((await db.execute(select(Project.id).where(Project.owner_id == user.id))).scalars().all())
    if project_id is not None:
        if project_id not in owned_ids:
            raise HTTPException(status_code=404, detail="Project not found")
        owned_ids = [project_id]
    if not owned_ids:
        return []

    rows = (
        await db.execute(
            select(Alert).where(Alert.project_id.in_(owned_ids)).order_by(Alert.status != "open", desc(Alert.triggered_at)).limit(50)
        )
    ).scalars().all()
    return [
        {
            "id": str(a.id),
            "project_id": str(a.project_id),
            "metric_name": a.metric_name,
            "threshold": a.threshold,
            "observed_value": a.observed_value,
            "severity": a.severity,
            "status": a.status,
            "message": a.message,
            "triggered_at": a.triggered_at,
            "resolved_at": a.resolved_at,
        }
        for a in rows
    ]


@router.post("/api/monitoring/alerts/{alert_id}/resolve", dependencies=[Depends(require_csrf)])
async def resolve_alert(
    alert_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    alert = await db.get(Alert, alert_id)
    if alert is None:
        raise HTTPException(status_code=404, detail="Alert not found")
    await get_owned_project(alert.project_id, user=user, db=db)
    alert.status = "resolved"
    alert.resolved_at = datetime.now(timezone.utc)
    await db.commit()
    return {"id": str(alert.id), "status": alert.status}


@router.get("/api/infrastructure/status")
async def infrastructure_status(
    project_id: UUID | None = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    cfg = get_settings()
    if project_id is not None:
        projects = [await get_owned_project(project_id, user=user, db=db)]
        probe = await db.scalar(select(InfrastructureMetric).where(
            InfrastructureMetric.project_id == project_id, InfrastructureMetric.source == "http_probe"
        ).order_by(InfrastructureMetric.recorded_at.desc()).limit(1))
    else:
        projects = (
            await db.execute(select(Project).where(Project.owner_id == user.id).order_by(Project.created_at.desc()))
        ).scalars().all()
    hub = await db.get(DockerFeed, (user.id, "hub"))
    engine = await db.get(DockerFeed, (user.id, "engine"))
    return {
        "docker_hub_namespace": hub.namespace if hub else None,
        "docker_engine_synced_at": engine.synced_at if engine else None,
        "latest_probe": {
            "http_status": probe.http_status, "recorded_at": probe.recorded_at,
            "response_time_ms": probe.response_time_ms,
        } if project_id is not None and probe else None,
        "docker_inspection_enabled": cfg.enable_docker_inspection,
        "docker_api_configured": bool(cfg.docker_api_url),
        "github_oauth_configured": bool(
            cfg.github_app_client_id and cfg.github_app_client_secret and cfg.github_app_callback_url
        ),
        "github_app_configured": bool(
            cfg.github_app_slug
            and cfg.github_app_client_id
            and cfg.github_app_client_secret
            and cfg.github_app_private_key_base64
            and cfg.github_app_callback_url
        ),
        "kubernetes_configured": False,
        "prometheus_configured": False,
        "projects": [
            {
                "id": str(p.id),
                "name": p.name,
                "environment": p.environment,
                "health_url": p.health_url,
                "probe_allowed": bool(p.health_url and (cfg.app_env != "production" or (
                    p.health_url.startswith("https://") and p.health_url in {u.strip() for u in cfg.health_probe_allowed_urls.split(",")}
                ))),
            }
            for p in projects
        ],
    }
