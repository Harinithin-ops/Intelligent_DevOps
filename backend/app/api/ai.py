from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db, get_owned_project, require_csrf
from app.models.auth import User
from app.models.devops import AnomalyEvent, Prediction, InfrastructureMetric
from app.models.projects import Project
from app.schemas.devops import AnomalyAnalyzeRequest, AssistantQuery
from app.services.ml_engine import (
    FEATURE_NAMES,
    answer_devops_question,
    run_anomaly_detection,
    run_failure_prediction,
)

router = APIRouter(prefix="/api/ai", tags=["ai-intelligence"])


@router.get("/anomalies")
async def list_anomalies(
    project_id: UUID | None = None,
    limit: int = Query(default=25, ge=1, le=100),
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
            select(AnomalyEvent)
            .where(AnomalyEvent.project_id.in_(owned_ids))
            .order_by(desc(AnomalyEvent.detected_at))
            .limit(limit)
        )
    ).scalars().all()
    return [
        {
            "id": str(a.id),
            "project_id": str(a.project_id),
            "status": a.status,
            "anomaly_score": a.anomaly_score,
            "explanation": a.explanation,
            "metrics_snapshot": a.metrics_snapshot,
            "detected_at": a.detected_at,
        }
        for a in rows
    ]


@router.post("/analyze/latest/{project_id}", status_code=201, dependencies=[Depends(require_csrf)])
async def analyze_latest(project: Project = Depends(get_owned_project), db: AsyncSession = Depends(get_db)):
    metric = await db.scalar(select(InfrastructureMetric).where(
        InfrastructureMetric.project_id == project.id
    ).order_by(InfrastructureMetric.recorded_at.desc()).limit(1))
    if metric is None:
        raise HTTPException(422, "Record telemetry for this project first.")
    sample = {key: getattr(metric, key) for key in FEATURE_NAMES}
    if not any(value is not None for key, value in sample.items() if key != "restart_count") and not metric.restart_count:
        raise HTTPException(422, "The latest sample contains no measurements.")
    event = await run_anomaly_detection(db, project, sample, observed=metric)
    return {"status": event.status, "explanation": event.explanation}


@router.post("/analyze", status_code=201, dependencies=[Depends(require_csrf)])
async def analyze_anomalies(
    payload: AnomalyAnalyzeRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    project = await get_owned_project(UUID(payload.project_id), user=user, db=db)
    event = await run_anomaly_detection(
        db,
        project,
        {
            "cpu_percent": payload.cpu_percent,
            "memory_percent": payload.memory_percent,
            "disk_percent": payload.disk_percent,
            "network_kbps": payload.network_kbps,
            "response_time_ms": payload.response_time_ms,
            "error_rate": payload.error_rate,
            "restart_count": payload.restart_count,
        },
    )
    return {
        "id": str(event.id),
        "project_id": str(event.project_id),
        "status": event.status,
        "anomaly_score": event.anomaly_score,
        "explanation": event.explanation,
        "metrics_snapshot": event.metrics_snapshot,
        "detected_at": event.detected_at,
    }


@router.get("/predictions")
async def list_predictions(
    project_id: UUID | None = None,
    limit: int = Query(default=25, ge=1, le=100),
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
            select(Prediction)
            .where(Prediction.project_id.in_(owned_ids))
            .order_by(desc(Prediction.created_at))
            .limit(limit)
        )
    ).scalars().all()
    return [
        {
            "id": str(p.id),
            "project_id": str(p.project_id),
            "metric_name": p.metric_name,
            "risk_level": p.risk_level,
            "forecast_window": p.forecast_window,
            "prediction_summary": p.prediction_summary,
            "contributing_metrics": p.contributing_metrics,
            "recommended_action": p.recommended_action,
            "confidence": p.confidence,
            "created_at": p.created_at,
        }
        for p in rows
    ]


@router.post("/predict/{project_id}", dependencies=[Depends(require_csrf)])
async def generate_predictions(
    project: Project = Depends(get_owned_project),
    db: AsyncSession = Depends(get_db),
):
    preds = await run_failure_prediction(db, project)
    return {
        "generated": len(preds),
        "predictions": [
            {
                "id": str(p.id),
                "metric_name": p.metric_name,
                "risk_level": p.risk_level,
                "forecast_window": p.forecast_window,
                "prediction_summary": p.prediction_summary,
                "recommended_action": p.recommended_action,
                "confidence": p.confidence,
            }
            for p in preds
        ],
    }


@router.post("/assistant", dependencies=[Depends(require_csrf)])
async def devops_assistant(
    payload: AssistantQuery,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    owned_ids = list((await db.execute(select(Project.id).where(Project.owner_id == user.id))).scalars().all())
    if payload.project_id:
        pid = UUID(payload.project_id)
        if pid not in owned_ids:
            raise HTTPException(status_code=404, detail="Project not found")
        owned_ids = [pid]

    return await answer_devops_question(db, owned_ids, payload.question)
