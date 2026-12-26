from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, Session, mapped_column, with_loader_criteria
from sqlalchemy import event, func, select
from app.models.projects import Repository

from app.core.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Environment(Base):
    __tablename__ = "environments"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(40), default="local-docker")
    target_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    namespace: Mapped[str | None] = mapped_column(String(120), nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="configured")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class WebhookSource:
    # Null denotes local activity. Historical webhook rows with unknown source stay hidden.
    webhook_repo_id: Mapped[str | None] = mapped_column(String(32), nullable=True)


@event.listens_for(Session, "do_orm_execute")
def scope_webhook_records(statement):
    if statement.is_select:
        for model in (Pipeline, PipelineRun, Deployment):
            verified = select(Repository.id).where(
                Repository.project_id == model.project_id,
                Repository.access_expires_at > func.now(),
                Repository.github_repo_id == model.webhook_repo_id,
            ).correlate(model).exists()
            statement.statement = statement.statement.options(with_loader_criteria(
                model, model.webhook_repo_id.is_(None) | verified, include_aliases=True))


class Pipeline(WebhookSource, Base):
    __tablename__ = "pipelines"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    repository_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("repositories.id", ondelete="SET NULL"), nullable=True)
    name: Mapped[str] = mapped_column(String(120))
    workflow_file: Mapped[str] = mapped_column(String(200), default=".github/workflows/ci-cd.yml")
    branch: Mapped[str] = mapped_column(String(100), default="main")
    status: Mapped[str] = mapped_column(String(30), default="idle")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class PipelineRun(WebhookSource, Base):
    __tablename__ = "pipeline_runs"
    github_url: Mapped[str | None] = mapped_column(String(400), nullable=True)

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    pipeline_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("pipelines.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    commit_sha: Mapped[str | None] = mapped_column(String(64), nullable=True)
    branch: Mapped[str] = mapped_column(String(100), default="main")
    trigger_source: Mapped[str] = mapped_column(String(40), default="github_webhook")
    status: Mapped[str] = mapped_column(String(30), default="queued")
    test_status: Mapped[str] = mapped_column(String(30), default="pending")
    security_status: Mapped[str] = mapped_column(String(30), default="pending")
    duration_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    logs: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Deployment(WebhookSource, Base):
    __tablename__ = "deployments"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    environment_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("environments.id", ondelete="SET NULL"), nullable=True)
    pipeline_run_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("pipeline_runs.id", ondelete="SET NULL"), nullable=True)
    version: Mapped[str] = mapped_column(String(80))
    commit_sha: Mapped[str | None] = mapped_column(String(64), nullable=True)
    strategy: Mapped[str] = mapped_column(String(30), default="rolling")
    traffic_percent: Mapped[int] = mapped_column(Integer, default=100)
    status: Mapped[str] = mapped_column(String(30), default="pending")
    health_status: Mapped[str] = mapped_column(String(30), default="unknown")
    previous_deployment_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    deployed_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class InfrastructureMetric(Base):
    __tablename__ = "infrastructure_metrics"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    source: Mapped[str] = mapped_column(String(60), default="http_probe")
    cpu_percent: Mapped[float | None] = mapped_column(Float, nullable=True)
    memory_percent: Mapped[float | None] = mapped_column(Float, nullable=True)
    disk_percent: Mapped[float | None] = mapped_column(Float, nullable=True)
    network_kbps: Mapped[float | None] = mapped_column(Float, nullable=True)
    response_time_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    error_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    restart_count: Mapped[int] = mapped_column(Integer, default=0)
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class Alert(Base):
    __tablename__ = "alerts"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    metric_name: Mapped[str] = mapped_column(String(80))
    threshold: Mapped[float] = mapped_column(Float)
    observed_value: Mapped[float] = mapped_column(Float)
    severity: Mapped[str] = mapped_column(String(20), default="warning")
    status: Mapped[str] = mapped_column(String(20), default="open")
    message: Mapped[str] = mapped_column(String(500))
    triggered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class WebsiteCheck(Base):
    __tablename__ = "website_checks"

    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    target_url: Mapped[str] = mapped_column(String(500))
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    http_status: Mapped[int | None] = mapped_column(Integer)
    response_time_ms: Mapped[float] = mapped_column(Float)
    tls_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    healthy: Mapped[bool] = mapped_column(Boolean)
    error: Mapped[str | None] = mapped_column(String(100))


class DeliveryEvent(Base):
    __tablename__ = "delivery_events"

    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    repository_id: Mapped[UUID | None] = mapped_column(Uuid(), ForeignKey("repositories.id", ondelete="CASCADE"))
    event_key: Mapped[str] = mapped_column(String(180))
    stage: Mapped[str] = mapped_column(String(30))
    commit_sha: Mapped[str | None] = mapped_column(String(64))
    deployment_id: Mapped[str | None] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(30))
    title: Mapped[str] = mapped_column(String(250))
    url: Mapped[str | None] = mapped_column(String(500))
    duration_seconds: Mapped[float | None] = mapped_column(Float)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    __table_args__ = (UniqueConstraint("project_id", "event_key", name="uq_delivery_event"),)


class AnomalyEvent(Base):
    __tablename__ = "anomaly_events"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(20))
    anomaly_score: Mapped[float] = mapped_column(Float)
    explanation: Mapped[str] = mapped_column(String(500))
    metrics_snapshot: Mapped[dict] = mapped_column(JSON)
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class Prediction(Base):
    __tablename__ = "predictions"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    metric_name: Mapped[str] = mapped_column(String(80))
    risk_level: Mapped[str] = mapped_column(String(20))
    forecast_window: Mapped[str] = mapped_column(String(80))
    prediction_summary: Mapped[str] = mapped_column(String(500))
    contributing_metrics: Mapped[dict] = mapped_column(JSON)
    recommended_action: Mapped[str] = mapped_column(String(500))
    confidence: Mapped[float] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class RecoveryPolicy(Base):
    __tablename__ = "recovery_policies"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    trigger_condition: Mapped[str] = mapped_column(String(120))
    action_type: Mapped[str] = mapped_column(String(60))
    cooldown_seconds: Mapped[int] = mapped_column(Integer, default=300)
    max_retries: Mapped[int] = mapped_column(Integer, default=3)
    requires_approval: Mapped[bool] = mapped_column(Boolean, default=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class RecoveryAction(Base):
    __tablename__ = "recovery_actions"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    policy_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("recovery_policies.id", ondelete="SET NULL"), nullable=True)
    action_type: Mapped[str] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(30), default="pending_approval")
    reason: Mapped[str] = mapped_column(String(500))
    requires_approval: Mapped[bool] = mapped_column(Boolean, default=True)
    approved_by: Mapped[str | None] = mapped_column(String(254), nullable=True)
    executed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    result_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class SecurityScan(Base):
    __tablename__ = "security_scans"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    scanner: Mapped[str] = mapped_column(String(60), default="dependency-audit")
    target: Mapped[str] = mapped_column(String(250))
    status: Mapped[str] = mapped_column(String(30), default="completed")
    policy_passed: Mapped[bool] = mapped_column(Boolean, default=True)
    critical_count: Mapped[int] = mapped_column(Integer, default=0)
    high_count: Mapped[int] = mapped_column(Integer, default=0)
    medium_count: Mapped[int] = mapped_column(Integer, default=0)
    low_count: Mapped[int] = mapped_column(Integer, default=0)
    summary: Mapped[str | None] = mapped_column(String(500), nullable=True)
    scanned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class Vulnerability(Base):
    __tablename__ = "vulnerabilities"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    scan_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("security_scans.id", ondelete="CASCADE"), index=True)
    package_name: Mapped[str] = mapped_column(String(120))
    installed_version: Mapped[str] = mapped_column(String(60))
    fixed_version: Mapped[str | None] = mapped_column(String(60), nullable=True)
    cve_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    severity: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(30), default="open")


class Incident(Base):
    __tablename__ = "incidents"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    deployment_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("deployments.id", ondelete="SET NULL"), nullable=True)
    title: Mapped[str] = mapped_column(String(200))
    severity: Mapped[str] = mapped_column(String(20), default="medium")
    status: Mapped[str] = mapped_column(String(30), default="open")
    root_cause: Mapped[str | None] = mapped_column(String(500), nullable=True)
    resolution_notes: Mapped[str | None] = mapped_column(String(500), nullable=True)
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CostReport(Base):
    __tablename__ = "cost_reports"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    environment: Mapped[str] = mapped_column(String(40), default="staging")
    is_estimate: Mapped[bool] = mapped_column(Boolean, default=True)
    estimated_monthly_usd: Mapped[float] = mapped_column(Float, default=0.0)
    potential_savings_usd: Mapped[float] = mapped_column(Float, default=0.0)
    cpu_avg_percent: Mapped[float | None] = mapped_column(Float, nullable=True)
    memory_avg_percent: Mapped[float | None] = mapped_column(Float, nullable=True)
    recommendations: Mapped[list] = mapped_column(JSON, default=list)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
