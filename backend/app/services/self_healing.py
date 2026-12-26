from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth import AuditLog
from app.models.devops import Deployment, Incident, RecoveryAction, RecoveryPolicy
from app.models.projects import Project


async def evaluate_recovery(
    db: AsyncSession,
    project: Project,
    trigger_condition: str,
    reason: str,
    actor_email: str,
) -> dict:
    """Evaluate recovery policies with cooldowns, retry caps, and manual approval gates."""
    policy = (
        await db.execute(
            select(RecoveryPolicy)
            .where(
                RecoveryPolicy.project_id == project.id,
                RecoveryPolicy.trigger_condition == trigger_condition,
                RecoveryPolicy.enabled.is_(True),
            )
            .order_by(RecoveryPolicy.created_at.desc())
        )
    ).scalars().first()

    if policy is None:
        action = RecoveryAction(
            project_id=project.id,
            action_type="create_incident",
            status="skipped",
            reason=f"No enabled recovery policy matched trigger '{trigger_condition}'",
            requires_approval=False,
            result_message="Created audit record only; configure a recovery policy to enable controlled recovery.",
        )
        db.add(action)
        await db.commit()
        await db.refresh(action)
        return {"decision": "no_policy", "action": action}

    now = datetime.now(timezone.utc)
    recent_actions = (
        await db.execute(
            select(RecoveryAction)
            .where(RecoveryAction.policy_id == policy.id, RecoveryAction.status.in_(
                ["executed", "recorded", "pending_approval"]
            ))
            .order_by(desc(RecoveryAction.created_at))
            .limit(20)
        )
    ).scalars().all()

    # Cooldown protection against automated recovery loops
    if recent_actions:
        last = recent_actions[0]
        last_ts = last.created_at if last.created_at.tzinfo else last.created_at.replace(tzinfo=timezone.utc)
        if (now - last_ts) < timedelta(seconds=policy.cooldown_seconds):
            action = RecoveryAction(
                project_id=project.id,
                policy_id=policy.id,
                action_type=policy.action_type,
                status="blocked_cooldown",
                reason=reason,
                requires_approval=policy.requires_approval,
                result_message=f"Blocked by {policy.cooldown_seconds}s cooldown window.",
            )
            db.add(action)
            await db.commit()
            await db.refresh(action)
            return {"decision": "cooldown_active", "action": action}

    window_start = now - timedelta(hours=1)
    executed_last_hour = [
        a
        for a in recent_actions
        if a.status in {"executed", "recorded"}
        and (a.created_at if a.created_at.tzinfo else a.created_at.replace(tzinfo=timezone.utc)) >= window_start
    ]
    if len(executed_last_hour) >= policy.max_retries:
        incident = Incident(
            project_id=project.id,
            title=f"Recovery retry cap reached for {project.name}",
            severity="high",
            status="open",
            root_cause=f"Policy '{policy.name}' hit max_retries={policy.max_retries} within 1 hour.",
        )
        db.add(incident)
        action = RecoveryAction(
            project_id=project.id,
            policy_id=policy.id,
            action_type=policy.action_type,
            status="blocked_max_retries",
            reason=reason,
            requires_approval=policy.requires_approval,
            result_message="Max retries reached; escalated to open incident.",
        )
        db.add(action)
        await db.commit()
        await db.refresh(action)
        return {"decision": "max_retries_escalated", "action": action}

    if policy.requires_approval:
        action = RecoveryAction(
            project_id=project.id,
            policy_id=policy.id,
            action_type=policy.action_type,
            status="pending_approval",
            reason=reason,
            requires_approval=True,
            result_message="Awaiting operator approval before execution.",
        )
        db.add(action)
        db.add(
            AuditLog(
                action="recovery.pending_approval",
                resource_type="project",
                resource_id=str(project.id),
                detail=f"Policy '{policy.name}' queued '{policy.action_type}' for approval by {actor_email}",
            )
        )
        await db.commit()
        await db.refresh(action)
        return {"decision": "pending_approval", "action": action}

    # Execute safe, policy-approved low-risk recovery record
    status = "recorded" if policy.action_type in {"restart_container", "scale_replicas"} else "executed"
    result_msg = await _apply_recovery_record(db, project, policy.action_type)
    action = RecoveryAction(
        project_id=project.id,
        policy_id=policy.id,
        action_type=policy.action_type,
        status=status,
        reason=reason,
        requires_approval=False,
        approved_by="policy:auto",
        executed_at=now,
        result_message=result_msg,
    )
    db.add(action)
    db.add(
        AuditLog(
            action=f"recovery.{status}",
            resource_type="project",
            resource_id=str(project.id),
            detail=f"Automatically {status} '{policy.action_type}' for {project.name}",
        )
    )
    await db.commit()
    await db.refresh(action)
    return {"decision": status, "action": action}


async def _apply_recovery_record(db: AsyncSession, project: Project, action_type: str) -> str:
    if action_type == "rollback_deployment":
        deployments = (
            await db.execute(
                select(Deployment)
                .where(Deployment.project_id == project.id, Deployment.status == "succeeded")
                .order_by(desc(Deployment.created_at))
                .limit(2)
            )
        ).scalars().all()
        if len(deployments) >= 2:
            latest, previous = deployments[0], deployments[1]
            latest.status = "rolled_back"
            rollback = Deployment(
                project_id=project.id,
                environment_id=previous.environment_id,
                version=previous.version,
                commit_sha=previous.commit_sha,
                strategy="rollback",
                traffic_percent=100,
                status="succeeded",
                health_status="unknown",
                previous_deployment_id=latest.id,
                deployed_by="self-healing-engine",
            )
            db.add(rollback)
            return f"Recorded local rollback of deployment {latest.version} to previous version {previous.version}."
        return "No previous deployment found to roll back."
    if action_type == "create_incident":
        db.add(
            Incident(
                project_id=project.id,
                title=f"Automated incident for {project.name}",
                severity="high",
                status="open",
                root_cause="Triggered by self-healing policy",
            )
        )
        return "Opened incident record for operator triage."
    return f"Recorded {action_type} request for {project.name}. No infrastructure command was sent."
