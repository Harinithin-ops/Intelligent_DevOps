from sqlalchemy.ext.asyncio import AsyncSession

from app.models.devops import Alert, InfrastructureMetric


def evaluate_metric_alerts(db: AsyncSession, metric: InfrastructureMetric) -> list[Alert]:
    """Evaluate threshold alert conditions on ingested infrastructure metrics."""
    triggered: list[Alert] = []
    checks = [
        ("cpu_percent", metric.cpu_percent, 85.0, "high", "CPU utilization exceeded 85%"),
        ("memory_percent", metric.memory_percent, 85.0, "high", "Memory utilization exceeded 85%"),
        ("disk_percent", metric.disk_percent, 90.0, "critical", "Disk utilization exceeded 90%"),
        ("error_rate", metric.error_rate, 5.0, "critical", "Error rate exceeded 5%"),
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
