from datetime import datetime
from uuid import UUID
from pydantic import BaseModel, Field


class PipelineCreate(BaseModel):
    repository_id: UUID | None = None
    project_id: str
    name: str = Field(min_length=1, max_length=120)
    workflow_file: str = Field(default=".github/workflows/ci-cd.yml", min_length=1, max_length=200)
    branch: str = Field(default="main", min_length=1, max_length=100)


class PipelineRunCreate(BaseModel):
    commit_sha: str | None = Field(default=None, max_length=64)
    branch: str = Field(default="main", min_length=1, max_length=100)
    trigger_source: str = Field(default="manual", max_length=40)


class DeploymentCreate(BaseModel):
    project_id: str
    version: str = Field(min_length=1, max_length=80)
    commit_sha: str | None = Field(default=None, max_length=64)
    strategy: str = Field(default="rolling", pattern=r"^(rolling|blue-green|canary)$")
    traffic_percent: int = Field(default=100, ge=1, le=100)


class MetricIngest(BaseModel):
    project_id: str
    source: str = Field(default="agent", max_length=60)
    cpu_percent: float | None = Field(default=None, ge=0, le=100)
    memory_percent: float | None = Field(default=None, ge=0, le=100)
    disk_percent: float | None = Field(default=None, ge=0, le=100)
    network_kbps: float | None = Field(default=None, ge=0)
    response_time_ms: float | None = Field(default=None, ge=0)
    error_rate: float | None = Field(default=None, ge=0, le=100)
    restart_count: int = Field(default=0, ge=0)


class AnomalyAnalyzeRequest(BaseModel):
    project_id: str
    cpu_percent: float | None = Field(default=None, ge=0, le=100)
    memory_percent: float | None = Field(default=None, ge=0, le=100)
    disk_percent: float | None = Field(default=None, ge=0, le=100)
    network_kbps: float | None = Field(default=None, ge=0)
    response_time_ms: float | None = Field(default=None, ge=0)
    error_rate: float | None = Field(default=None, ge=0, le=100)
    restart_count: int = Field(default=0, ge=0)


class AssistantQuery(BaseModel):
    project_id: str | None = None
    question: str = Field(min_length=3, max_length=1000)


class RecoveryPolicyCreate(BaseModel):
    project_id: str
    name: str = Field(min_length=1, max_length=120)
    trigger_condition: str = Field(default="health_check_failed", max_length=120)
    action_type: str = Field(default="restart_container", pattern=r"^(restart_container|scale_replicas|rollback_deployment|create_incident)$")
    cooldown_seconds: int = Field(default=300, ge=30, le=86400)
    max_retries: int = Field(default=3, ge=1, le=10)
    requires_approval: bool = True
    enabled: bool = True


class RecoveryEvaluateRequest(BaseModel):
    project_id: str
    trigger_condition: str = Field(default="health_check_failed", max_length=120)
    reason: str = Field(default="Automated health verification failed", max_length=500)


class SecurityScanCreate(BaseModel):
    project_id: str
    scanner: str = Field(default="trivy-config-audit", max_length=60)
    target: str = Field(min_length=1, max_length=250)
    trivy_report: dict | None = None


class IncidentCreate(BaseModel):
    project_id: str
    title: str = Field(min_length=3, max_length=200)
    severity: str = Field(default="medium", pattern=r"^(low|medium|high|critical)$")
    root_cause: str | None = Field(default=None, max_length=500)
    deployment_id: str | None = None


class IncidentResolve(BaseModel):
    resolution_notes: str = Field(min_length=3, max_length=500)
    root_cause: str | None = Field(default=None, max_length=500)


class CostEstimateRequest(BaseModel):
    project_id: str
    environment: str | None = Field(default=None, max_length=40)
    allocated_vcpu: float = Field(default=2.0, gt=0, le=128)
    allocated_memory_gb: float = Field(default=4.0, gt=0, le=512)
