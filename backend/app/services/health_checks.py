from __future__ import annotations

import time
from datetime import datetime, timezone

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.devops import Alert, InfrastructureMetric
from app.models.projects import Project
from app.services.repositories import validate_health_url


async def probe_project_health(db: AsyncSession, project: Project) -> dict:
    """Execute a real HTTP GET health check against an explicitly configured project health_url."""
    if not project.health_url:
        raise ValueError("Project does not have a health_url configured")

    cfg = get_settings()
    target_url = validate_health_url(
        project.health_url,
        allow_private_in_dev=(cfg.app_env != "production"),
    )
    assert target_url is not None
    production = cfg.app_env == "production"
    if production:
        allowed_urls = {url.strip() for url in cfg.health_probe_allowed_urls.split(",")}
        if httpx.URL(target_url).scheme != "https" or target_url not in allowed_urls:
            raise ValueError("This health URL is not approved for production probes")

    start = time.perf_counter()
    http_status: int | None = None
    error_detail: str | None = None
    try:
        async with httpx.AsyncClient(timeout=8.0, follow_redirects=not production, trust_env=not production) as client:
            async with client.stream("GET", target_url) as response:
                http_status = response.status_code
    except httpx.HTTPError as exc:
        error_detail = type(exc).__name__

    elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
    is_error = http_status is None or http_status >= 500 or (production and 300 <= http_status < 400)
    error_rate = 100.0 if is_error else 0.0

    metric = InfrastructureMetric(
        project_id=project.id,
        source="http_probe",
        response_time_ms=elapsed_ms,
        error_rate=error_rate,
        http_status=http_status,
        recorded_at=datetime.now(timezone.utc),
    )
    db.add(metric)

    alerts_created: list[Alert] = []
    if is_error:
        alert = Alert(
            project_id=project.id,
            metric_name="http_availability",
            threshold=1.0,
            observed_value=0.0,
            severity="critical",
            status="open",
            message=f"Health probe failed for {project.name} ({error_detail or f'HTTP {http_status}'})",
        )
        db.add(alert)
        alerts_created.append(alert)
    elif elapsed_ms > 2000.0:
        alert = Alert(
            project_id=project.id,
            metric_name="response_time_ms",
            threshold=2000.0,
            observed_value=elapsed_ms,
            severity="warning",
            status="open",
            message=f"High response latency ({elapsed_ms} ms) detected on {project.name}",
        )
        db.add(alert)
        alerts_created.append(alert)

    await db.commit()
    await db.refresh(metric)

    return {
        "project_id": str(project.id),
        "target_url": target_url,
        "healthy": not is_error,
        "http_status": http_status,
        "response_time_ms": elapsed_ms,
        "error": error_detail,
        "alerts_triggered": len(alerts_created),
        "recorded_at": metric.recorded_at,
    }


def evaluate_metric_alerts(db: AsyncSession, metric: InfrastructureMetric) -> list[Alert]:
    """Evaluate threshold alert conditions on ingested infrastructure metrics."""
    triggered: list[Alert] = []
    checks = [
        ("cpu_percent", metric.cpu_percent, 85.0, "high", "CPU utilization exceeded 85%"),
        ("memory_percent", metric.memory_percent, 85.0, "high", "Memory utilization exceeded 85%"),
        ("disk_percent", metric.disk_percent, 90.0, "critical", "Disk utilization exceeded 90%"),
        ("error_rate", metric.error_rate, 5.0, "critical", "HTTP 5xx error rate exceeded 5%"),
        ("response_time_ms", metric.response_time_ms, 2000.0, "warning", "Response time exceeded 2000 ms"),
    ]
    for name, value, threshold, severity, message in checks:
        if value is not None and value > threshold:
            alert = Alert(
                project_id=metric.project_id,
                metric_name=name,
                threshold=threshold,
                observed_value=float(value),
                severity=severity,
                status="open",
                message=f"{message} (observed {value:.2f})",
            )
            db.add(alert)
            triggered.append(alert)
    return triggered
