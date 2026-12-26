from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db, get_owned_project, require_csrf
from app.models.auth import AuditLog, User
from app.models.devops import (
    CostReport,
    Deployment,
    Incident,
    RecoveryAction,
    RecoveryPolicy,
    SecurityScan,
    Vulnerability,
)
from app.models.projects import Project
from app.schemas.devops import (
    CostEstimateRequest,
    IncidentCreate,
    IncidentResolve,
    RecoveryEvaluateRequest,
    RecoveryPolicyCreate,
    SecurityScanCreate,
)
from app.services.cost_analysis import generate_cost_estimate
from app.services.security_scan import record_security_scan
from app.services.self_healing import _apply_recovery_record, evaluate_recovery

router = APIRouter(tags=["operations"])


async def _owned_ids(db: AsyncSession, user: User, project_id: UUID | None) -> list[UUID]:
    if project_id is not None:
        await get_owned_project(project_id, user=user, db=db)
        return [project_id]
    return list((await db.execute(select(Project.id).where(Project.owner_id == user.id))).scalars().all())


@router.get("/api/recovery/policies")
async def list_recovery_policies(
    project_id: UUID | None = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    owned = await _owned_ids(db, user, project_id)
    if not owned:
        return []
    rows = (
        await db.execute(
            select(RecoveryPolicy).where(RecoveryPolicy.project_id.in_(owned)).order_by(desc(RecoveryPolicy.created_at))
        )
    ).scalars().all()
    return [
        {
            "id": str(r.id),
            "project_id": str(r.project_id),
            "name": r.name,
            "trigger_condition": r.trigger_condition,
            "action_type": r.action_type,
            "cooldown_seconds": r.cooldown_seconds,
            "max_retries": r.max_retries,
            "requires_approval": r.requires_approval,
            "enabled": r.enabled,
        }
        for r in rows
    ]


@router.post("/api/recovery/policies", status_code=201, dependencies=[Depends(require_csrf)])
async def create_recovery_policy(
    payload: RecoveryPolicyCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    project = await get_owned_project(UUID(payload.project_id), user=user, db=db)
    policy = RecoveryPolicy(
        project_id=project.id,
        name=payload.name.strip(),
        trigger_condition=payload.trigger_condition.strip(),
        action_type=payload.action_type,
        cooldown_seconds=payload.cooldown_seconds,
        max_retries=payload.max_retries,
        requires_approval=payload.requires_approval,
        enabled=payload.enabled,
    )
    db.add(policy)
    await db.commit()
    await db.refresh(policy)
    return {"id": str(policy.id), "name": policy.name, "action_type": policy.action_type}


@router.get("/api/recovery/actions")
async def list_recovery_actions(
    project_id: UUID | None = None,
    limit: int = Query(default=25, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    owned = await _owned_ids(db, user, project_id)
    if not owned:
        return []
    rows = (
        await db.execute(
            select(RecoveryAction)
            .where(RecoveryAction.project_id.in_(owned))
            .order_by(RecoveryAction.status != "pending_approval", desc(RecoveryAction.created_at))
            .limit(limit)
        )
    ).scalars().all()
    return [
        {
            "id": str(a.id),
            "project_id": str(a.project_id),
            "action_type": a.action_type,
            "status": a.status,
            "reason": a.reason,
            "requires_approval": a.requires_approval,
            "approved_by": a.approved_by,
            "result_message": a.result_message,
            "created_at": a.created_at,
            "executed_at": a.executed_at,
        }
        for a in rows
    ]


@router.post("/api/recovery/evaluate", dependencies=[Depends(require_csrf)])
async def trigger_recovery_evaluation(
    payload: RecoveryEvaluateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    project = await get_owned_project(UUID(payload.project_id), user=user, db=db)
    result = await evaluate_recovery(db, project, payload.trigger_condition, payload.reason, user.email)
    action = result["action"]
    return {
        "decision": result["decision"],
        "action": {
            "id": str(action.id),
            "status": action.status,
            "action_type": action.action_type,
            "result_message": action.result_message,
        },
    }


@router.post("/api/recovery/actions/{action_id}/approve", dependencies=[Depends(require_csrf)])
async def approve_recovery_action(
    action_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    action = await db.get(RecoveryAction, action_id)
    if action is None:
        raise HTTPException(status_code=404, detail="Recovery action not found")
    project = await get_owned_project(action.project_id, user=user, db=db)
    if action.status != "pending_approval":
        raise HTTPException(status_code=409, detail=f"Action cannot be approved from state '{action.status}'")

    result_msg = await _apply_recovery_record(db, project, action.action_type)
    action.status = "executed" if action.action_type == "create_incident" else "recorded"
    action.approved_by = user.email
    action.executed_at = datetime.now(timezone.utc) if action.status == "executed" else None
    action.result_message = result_msg
    db.add(
        AuditLog(
            user_id=user.id,
            action="recovery.approved",
            resource_type="recovery_action",
            resource_id=str(action.id),
            detail=f"Approved and {action.status} '{action.action_type}'",
        )
    )
    await db.commit()
    return {"id": str(action.id), "status": action.status, "result_message": action.result_message}


@router.get("/api/security/scans")
async def list_security_scans(
    project_id: UUID | None = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    owned = await _owned_ids(db, user, project_id)
    if not owned:
        return []
    scans = (
        await db.execute(
            select(SecurityScan).where(SecurityScan.project_id.in_(owned)).order_by(desc(SecurityScan.scanned_at)).limit(25)
        )
    ).scalars().all()
    scan_ids = [s.id for s in scans]
    vulns_by_scan: dict[UUID, list[Vulnerability]] = {sid: [] for sid in scan_ids}
    if scan_ids:
        vulns = (await db.execute(select(Vulnerability).where(Vulnerability.scan_id.in_(scan_ids)))).scalars().all()
        for v in vulns:
            vulns_by_scan.setdefault(v.scan_id, []).append(v)

    return [
        {
            "id": str(s.id),
            "project_id": str(s.project_id),
            "scanner": s.scanner,
            "target": s.target,
            "status": s.status,
            "policy_passed": s.policy_passed,
            "critical_count": s.critical_count,
            "high_count": s.high_count,
            "medium_count": s.medium_count,
            "low_count": s.low_count,
            "summary": s.summary,
            "scanned_at": s.scanned_at,
            "vulnerabilities": [
                {
                    "id": str(v.id),
                    "package_name": v.package_name,
                    "installed_version": v.installed_version,
                    "fixed_version": v.fixed_version,
                    "cve_id": v.cve_id,
                    "severity": v.severity,
                    "title": v.title,
                }
                for v in vulns_by_scan.get(s.id, [])
            ],
        }
        for s in scans
    ]


@router.post("/api/security/scans", status_code=201, dependencies=[Depends(require_csrf)])
async def create_security_scan(
    payload: SecurityScanCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    project = await get_owned_project(UUID(payload.project_id), user=user, db=db)
    scan = await record_security_scan(db, project, payload.scanner, payload.target, payload.trivy_report)
    return {
        "id": str(scan.id),
        "project_id": str(scan.project_id),
        "policy_passed": scan.policy_passed,
        "critical_count": scan.critical_count,
        "high_count": scan.high_count,
        "medium_count": scan.medium_count,
        "low_count": scan.low_count,
        "summary": scan.summary,
    }


@router.get("/api/incidents")
async def list_incidents(
    project_id: UUID | None = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    owned = await _owned_ids(db, user, project_id)
    if not owned:
        return []
    rows = (
        await db.execute(
            select(Incident).where(Incident.project_id.in_(owned)).order_by(Incident.status == "resolved", desc(Incident.detected_at)).limit(50)
        )
    ).scalars().all()
    return [
        {
            "id": str(i.id),
            "project_id": str(i.project_id),
            "title": i.title,
            "severity": i.severity,
            "status": i.status,
            "root_cause": i.root_cause,
            "resolution_notes": i.resolution_notes,
            "detected_at": i.detected_at,
            "resolved_at": i.resolved_at,
        }
        for i in rows
    ]


@router.post("/api/incidents", status_code=201, dependencies=[Depends(require_csrf)])
async def create_incident(
    payload: IncidentCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    project = await get_owned_project(UUID(payload.project_id), user=user, db=db)
    if payload.deployment_id:
        deployment = await db.get(Deployment, UUID(payload.deployment_id))
        if not deployment or deployment.project_id != project.id:
            raise HTTPException(404, "Deployment not found")
    inc = Incident(
        project_id=project.id,
        deployment_id=UUID(payload.deployment_id) if payload.deployment_id else None,
        title=payload.title.strip(),
        severity=payload.severity,
        status="open",
        root_cause=payload.root_cause,
    )
    db.add(inc)
    await db.commit()
    await db.refresh(inc)
    return {"id": str(inc.id), "title": inc.title, "severity": inc.severity, "status": inc.status}


@router.post("/api/incidents/{incident_id}/resolve", dependencies=[Depends(require_csrf)])
async def resolve_incident(
    incident_id: UUID,
    payload: IncidentResolve,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    inc = await db.get(Incident, incident_id)
    if inc is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    await get_owned_project(inc.project_id, user=user, db=db)
    inc.status = "resolved"
    inc.resolution_notes = payload.resolution_notes
    if payload.root_cause:
        inc.root_cause = payload.root_cause
    inc.resolved_at = datetime.now(timezone.utc)
    await db.commit()
    return {"id": str(inc.id), "status": inc.status, "resolved_at": inc.resolved_at}


@router.get("/api/cost/reports")
async def list_cost_reports(
    project_id: UUID | None = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    owned = await _owned_ids(db, user, project_id)
    if not owned:
        return []
    rows = (
        await db.execute(
            select(CostReport).where(CostReport.project_id.in_(owned)).order_by(desc(CostReport.generated_at)).limit(25)
        )
    ).scalars().all()
    return [
        {
            "id": str(c.id),
            "project_id": str(c.project_id),
            "environment": c.environment,
            "is_estimate": c.is_estimate,
            "estimated_monthly_usd": c.estimated_monthly_usd,
            "potential_savings_usd": c.potential_savings_usd,
            "cpu_avg_percent": c.cpu_avg_percent,
            "memory_avg_percent": c.memory_avg_percent,
            "recommendations": c.recommendations,
            "generated_at": c.generated_at,
        }
        for c in rows
    ]


@router.post("/api/cost/estimate", status_code=201, dependencies=[Depends(require_csrf)])
async def create_cost_estimate(
    payload: CostEstimateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    project = await get_owned_project(UUID(payload.project_id), user=user, db=db)
    report = await generate_cost_estimate(
        db, project, payload.environment or project.environment, payload.allocated_vcpu, payload.allocated_memory_gb
    )
    return {
        "id": str(report.id),
        "is_estimate": report.is_estimate,
        "estimated_monthly_usd": report.estimated_monthly_usd,
        "potential_savings_usd": report.potential_savings_usd,
        "recommendations": report.recommendations,
    }
