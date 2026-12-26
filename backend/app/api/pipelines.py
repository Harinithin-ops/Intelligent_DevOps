from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

import re
import httpx
from fastapi import APIRouter, Header, Depends, HTTPException, Query
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db, get_owned_project, require_csrf
from app.models.auth import AuditLog, User
from app.models.devops import Deployment, Pipeline, PipelineRun
from app.models.projects import Project, Repository
from app.schemas.devops import DeploymentCreate, PipelineCreate, PipelineRunCreate

router = APIRouter(tags=["pipelines-and-deployments"])


async def _owned_project_ids(db: AsyncSession, user: User) -> list[UUID]:
    return list((await db.execute(select(Project.id).where(Project.owner_id == user.id))).scalars().all())


@router.get("/api/pipelines")
async def list_pipelines(
    project_id: UUID | None = None,
    limit: int = Query(default=25, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    owned_ids = await _owned_project_ids(db, user)
    if project_id is not None:
        if project_id not in owned_ids:
            raise HTTPException(status_code=404, detail="Project not found")
        owned_ids = [project_id]
    if not owned_ids:
        return {"pipelines": [], "runs": []}

    pipelines = (
        await db.execute(
            select(Pipeline).where(Pipeline.project_id.in_(owned_ids)).order_by(desc(Pipeline.created_at)).limit(limit)
        )
    ).scalars().all()
    runs = (
        await db.execute(
            select(PipelineRun)
            .where(PipelineRun.project_id.in_(owned_ids))
            .order_by(desc(PipelineRun.started_at))
            .limit(limit)
        )
    ).scalars().all()
    return {
        "pipelines": [
            {
                "id": str(p.id),
                "project_id": str(p.project_id),
                "repository_id": p.repository_id,
                "name": p.name,
                "workflow_file": p.workflow_file,
                "branch": p.branch,
                "status": p.status,
                "created_at": p.created_at,
            }
            for p in pipelines
        ],
        "runs": [
            {
                "id": str(r.id),
                "github_url": r.github_url,
                "pipeline_id": str(r.pipeline_id),
                "project_id": str(r.project_id),
                "commit_sha": r.commit_sha,
                "branch": r.branch,
                "trigger_source": r.trigger_source,
                "status": r.status,
                "test_status": r.test_status,
                "security_status": r.security_status,
                "duration_seconds": r.duration_seconds,
                "logs": r.logs,
                "started_at": r.started_at,
                "finished_at": r.finished_at,
            }
            for r in runs
        ],
    }


@router.post("/api/pipelines", status_code=201, dependencies=[Depends(require_csrf)])
async def create_pipeline(
    payload: PipelineCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    project = await get_owned_project(UUID(payload.project_id), user=user, db=db)
    if payload.repository_id:
        repo = await db.get(Repository, payload.repository_id)
        if not repo or not repo.github_repo_id or repo.project_id != project.id:
            raise HTTPException(404, "Repository not found")
    filename = workflow_filename(payload.workflow_file.strip())
    pipeline = Pipeline(
        repository_id=payload.repository_id,
        project_id=project.id,
        name=payload.name.strip(),
        workflow_file=".github/workflows/" + filename,
        branch=payload.branch.strip(),
        status="idle",
    )
    db.add(pipeline)
    await db.flush()
    db.add(
        AuditLog(
            user_id=user.id,
            action="pipeline.create",
            resource_type="pipeline",
            resource_id=str(pipeline.id),
            detail=f"Registered pipeline '{pipeline.name}'",
        )
    )
    await db.commit()
    await db.refresh(pipeline)
    return {
        "id": str(pipeline.id),
        "project_id": str(pipeline.project_id),
        "repository_id": pipeline.repository_id,
        "name": pipeline.name,
        "workflow_file": pipeline.workflow_file,
        "branch": pipeline.branch,
        "status": pipeline.status,
        "created_at": pipeline.created_at,
    }


def workflow_filename(path: str) -> str:
    filename = path.removeprefix(".github/workflows/")
    if not re.fullmatch(r"[A-Za-z0-9_. -]+[.]ya?ml", filename):
        raise HTTPException(422, "Provide a GitHub workflow filename such as ci-cd.yml")
    return filename


async def dispatch(db, user, pipeline_id, authorization, branch=None, retry=False):
    pipeline = await db.get(Pipeline, pipeline_id)
    if not pipeline:
        raise HTTPException(404, "Pipeline not found")
    await get_owned_project(pipeline.project_id, user=user, db=db)
    if not authorization.startswith("Bearer ") or not authorization[7:].strip():
        raise HTTPException(400, "Enter a GitHub token with Actions write permission")

    # Serialize dispatch and webhook processing for this repository.
    repo = await db.scalar(select(Repository).where(
        Repository.project_id == pipeline.project_id,
        Repository.id == pipeline.repository_id,
    ).with_for_update())
    if not repo or not repo.github_repo_id:
        raise HTTPException(409, "Register a pipeline with a linked repository first")
    if not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", repo.full_name) or repo.full_name.split("/")[1] in (".", ".."):
        raise HTTPException(422, "Invalid GitHub repository name")
    filename = workflow_filename(pipeline.workflow_file)
    branch = branch or pipeline.branch
    endpoint = f"https://api.github.com/repos/{repo.full_name}/actions/workflows/{filename}/dispatches"
    headers = {
        "Authorization": authorization,
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2026-03-10",
    }
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=False) as client:
            response = await client.post(endpoint, headers=headers, json={"ref": branch})
    except httpx.HTTPError:
        raise HTTPException(502, "Dispatch outcome unknown. Check GitHub Actions before retrying.") from None
    if response.status_code in (401, 403):
        raise HTTPException(403, "Check token expiry, repository access and Actions write permission")
    if response.status_code == 404:
        raise HTTPException(404, "Check the workflow filename and token repository access")
    if response.status_code == 422:
        raise HTTPException(422, "Check the branch, workflow_dispatch trigger and required workflow inputs")
    if response.status_code != 200:
        raise HTTPException(502, "GitHub did not confirm a run. Check Actions before retrying.")
    try:
        run_id = int(response.json()["workflow_run_id"])
    except (KeyError, ValueError, TypeError):
        raise HTTPException(502, "Missing run ID. Check Actions before retrying.") from None

    run = PipelineRun(
        pipeline_id=pipeline.id, project_id=pipeline.project_id, branch=branch,
        github_url=f"https://github.com/{repo.full_name}/actions/runs/{run_id}",
        trigger_source="retry" if retry else "manual", status="queued",
        logs=f"GitHub Actions run {run_id}",
    )
    pipeline.status = "queued"
    db.add(run)
    db.add(AuditLog(user_id=user.id, action="pipeline.dispatch", resource_type="pipeline",
                    resource_id=str(pipeline.id), detail=run.github_url))
    await db.commit()
    return {"id": run.id, "pipeline_id": pipeline.id, "project_id": pipeline.project_id,
            "branch": branch, "status": run.status, "started_at": run.started_at, "github_url": run.github_url}


@router.post("/api/pipelines/{pipeline_id}/runs", status_code=201, dependencies=[Depends(require_csrf)])
async def trigger_pipeline_run(
    pipeline_id: UUID,
    payload: PipelineRunCreate,
    authorization: str = Header(default=""),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    branch = payload.branch if "branch" in payload.model_fields_set else None
    return await dispatch(db, user, pipeline_id, authorization, branch)


@router.post("/api/pipelines/runs/{run_id}/retry", status_code=201, dependencies=[Depends(require_csrf)])
async def retry_pipeline_run(
    run_id: UUID,
    authorization: str = Header(default=""),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    prior = await db.get(PipelineRun, run_id)
    if not prior:
        raise HTTPException(404, "Pipeline run not found")
    await get_owned_project(prior.project_id, user=user, db=db)
    return await dispatch(db, user, prior.pipeline_id, authorization, prior.branch, retry=True)


@router.get("/api/deployments")
async def list_deployments(
    project_id: UUID | None = None,
    limit: int = Query(default=25, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    owned_ids = await _owned_project_ids(db, user)
    if project_id is not None:
        if project_id not in owned_ids:
            raise HTTPException(status_code=404, detail="Project not found")
        owned_ids = [project_id]
    if not owned_ids:
        return []

    rows = (
        await db.execute(
            select(Deployment)
            .where(Deployment.project_id.in_(owned_ids))
            .order_by(desc(Deployment.created_at))
            .limit(limit)
        )
    ).scalars().all()
    return [
        {
            "id": str(d.id),
            "project_id": str(d.project_id),
            "version": d.version,
            "commit_sha": d.commit_sha,
            "strategy": d.strategy,
            "traffic_percent": d.traffic_percent,
            "status": d.status,
            "health_status": d.health_status,
            "deployed_by": d.deployed_by,
            "created_at": d.created_at,
        }
        for d in rows
    ]


@router.post("/api/deployments", status_code=201, dependencies=[Depends(require_csrf)])
async def record_deployment(
    payload: DeploymentCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    project = await get_owned_project(UUID(payload.project_id), user=user, db=db)
    previous = (
        await db.execute(
            select(Deployment)
            .where(Deployment.project_id == project.id, Deployment.status == "succeeded")
            .order_by(desc(Deployment.created_at))
            .limit(1)
        )
    ).scalar_one_or_none()

    dep = Deployment(
        project_id=project.id,
        version=payload.version.strip(),
        commit_sha=payload.commit_sha,
        strategy=payload.strategy,
        traffic_percent=payload.traffic_percent,
        status="succeeded",
        health_status="unknown",
        previous_deployment_id=previous.id if previous else None,
        deployed_by=user.email,
    )
    db.add(dep)
    await db.flush()
    db.add(
        AuditLog(
            user_id=user.id,
            action="deployment.record",
            resource_type="deployment",
            resource_id=str(dep.id),
            detail=f"Recorded deployment {dep.version} ({dep.strategy}) for '{project.name}'",
        )
    )
    await db.commit()
    await db.refresh(dep)
    return {
        "id": str(dep.id),
        "project_id": str(dep.project_id),
        "version": dep.version,
        "strategy": dep.strategy,
        "traffic_percent": dep.traffic_percent,
        "status": dep.status,
        "health_status": dep.health_status,
        "created_at": dep.created_at,
    }


@router.post("/api/deployments/{deployment_id}/rollback", status_code=201, dependencies=[Depends(require_csrf)])
async def rollback_deployment(
    deployment_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    target = await db.get(Deployment, deployment_id)
    if target is None:
        raise HTTPException(status_code=404, detail="Deployment not found")
    project = await get_owned_project(target.project_id, user=user, db=db)

    if target.status != "succeeded":
        raise HTTPException(409, "Only a successful deployment can be rolled back")
    previous = None
    if target.previous_deployment_id:
        previous = await db.get(Deployment, target.previous_deployment_id)
    if previous is None or previous.project_id != project.id or previous.created_at >= target.created_at or previous.status != "succeeded":
        previous = (
            await db.execute(
                select(Deployment)
                .where(
                    Deployment.project_id == project.id,
                    Deployment.created_at < target.created_at,
                    Deployment.status == "succeeded",
                )
                .order_by(desc(Deployment.created_at))
                .limit(1)
            )
        ).scalar_one_or_none()
    if previous is None:
        raise HTTPException(status_code=400, detail="No previous successful deployment available for rollback")

    target.status = "rolled_back"
    restored = Deployment(
        project_id=project.id,
        version=previous.version,
        commit_sha=previous.commit_sha,
        strategy="rollback",
        traffic_percent=100,
        status="succeeded",
        health_status="unknown",
        previous_deployment_id=target.id,
        deployed_by=user.email,
    )
    db.add(restored)
    await db.flush()
    db.add(
        AuditLog(
            user_id=user.id,
            action="deployment.rollback",
            resource_type="deployment",
            resource_id=str(restored.id),
            detail=f"Recorded rollback of {target.version} -> {previous.version}",
        )
    )
    await db.commit()
    await db.refresh(restored)
    return {
        "id": str(restored.id),
        "version": restored.version,
        "strategy": restored.strategy,
        "status": restored.status,
        "created_at": restored.created_at,
    }
