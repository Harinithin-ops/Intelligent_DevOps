from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db, get_owned_project, require_csrf
from app.api.reports import github_authorization, verified_repository
from app.core.config import get_settings
from app.models.auth import AuditLog, User
from app.models.projects import Project, Repository
from app.schemas.projects import (
    PaginatedProjects,
    ProjectCreate,
    ProjectOut,
    ProjectUpdate,
    RepositoryInput,
    RepositoryOut,
)
from app.services.repositories import lock_repository, normalize_github_repository, validate_health_url

router = APIRouter(prefix="/api/projects", tags=["projects"])


def _serialize_repo(repo: Repository) -> RepositoryOut:
    return RepositoryOut(
        id=str(repo.id),
        project_id=str(repo.project_id),
        provider=repo.provider,
        verified=bool(repo.github_repo_id and repo.access_expires_at and
                      repo.access_expires_at.replace(tzinfo=timezone.utc) > datetime.now(timezone.utc)),
        full_name=repo.full_name,
        html_url=repo.html_url,
        default_branch=repo.default_branch,
        created_at=repo.created_at,
    )


def _serialize_project(project: Project, repos: list[Repository]) -> ProjectOut:
    return ProjectOut(
        id=str(project.id),
        docker_image=project.docker_image,
        vercel_project_id=project.vercel_project_id,
        vercel_repository=project.vercel_repository,
        name=project.name,
        description=project.description,
        health_url=project.health_url,
        environment=project.environment,
        created_at=project.created_at,
        updated_at=project.updated_at,
        repositories=[_serialize_repo(r) for r in repos],
    )


@router.get("", response_model=PaginatedProjects)
async def list_projects(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    total = (
        await db.execute(select(func.count(Project.id)).where(Project.owner_id == user.id))
    ).scalar_one()
    projects = (
        await db.execute(
            select(Project)
            .where(Project.owner_id == user.id)
            .order_by(Project.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
    ).scalars().all()

    project_ids = [p.id for p in projects]
    repos_by_project: dict[UUID, list[Repository]] = {pid: [] for pid in project_ids}
    if project_ids:
        repos = (
            await db.execute(
                select(Repository)
                .where(Repository.project_id.in_(project_ids))
                .order_by(Repository.created_at.asc())
            )
        ).scalars().all()
        for repo in repos:
            repos_by_project.setdefault(repo.project_id, []).append(repo)

    return PaginatedProjects(
        items=[_serialize_project(p, repos_by_project.get(p.id, [])) for p in projects],
        total=int(total),
        limit=limit,
        offset=offset,
    )


@router.post("", status_code=201, response_model=ProjectOut, dependencies=[Depends(require_csrf)])
async def create_project(
    payload: ProjectCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    cfg = get_settings()
    try:
        health_url = validate_health_url(payload.health_url, allow_private_in_dev=(cfg.app_env != "production"))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    project = Project(
        owner_id=user.id,
        name=payload.name.strip(),
        description=payload.description.strip() if payload.description else None,
        health_url=health_url,
        environment=payload.environment,
    )
    db.add(project)
    await db.flush()
    db.add(
        AuditLog(
            user_id=user.id,
            action="project.create",
            resource_type="project",
            resource_id=str(project.id),
            detail=f"Created project '{project.name}'",
        )
    )
    await db.commit()
    await db.refresh(project)
    return _serialize_project(project, [])


@router.patch("/{project_id}", response_model=ProjectOut, dependencies=[Depends(require_csrf)])
async def update_project(
    payload: ProjectUpdate,
    project: Project = Depends(get_owned_project),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    cfg = get_settings()
    if payload.name is not None:
        cleaned = payload.name.strip()
        if not cleaned:
            raise HTTPException(status_code=422, detail="Project name cannot be empty")
        project.name = cleaned
    if payload.description is not None:
        project.description = payload.description.strip() or None
    if payload.health_url is not None:
        try:
            project.health_url = validate_health_url(
                payload.health_url,
                allow_private_in_dev=(cfg.app_env != "production"),
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
    if "docker_image" in payload.model_fields_set:
        project.docker_image = payload.docker_image or None
    if payload.environment is not None:
        project.environment = payload.environment

    db.add(
        AuditLog(
            user_id=user.id,
            action="project.update",
            resource_type="project",
            resource_id=str(project.id),
            detail=f"Updated project '{project.name}'",
        )
    )
    await db.commit()
    await db.refresh(project)
    repos = (
        await db.execute(select(Repository).where(Repository.project_id == project.id))
    ).scalars().all()
    return _serialize_project(project, list(repos))


@router.delete("/{project_id}", status_code=204, dependencies=[Depends(require_csrf)])
async def delete_project(
    project: Project = Depends(get_owned_project),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    db.add(
        AuditLog(
            user_id=user.id,
            action="project.delete",
            resource_type="project",
            resource_id=str(project.id),
            detail=f"Deleted project '{project.name}'",
        )
    )
    await db.delete(project)
    await db.commit()


@router.post("/{project_id}/repositories", status_code=201, response_model=RepositoryOut, dependencies=[Depends(require_csrf)])
async def add_repository(
    payload: RepositoryInput,
    authorization: str = Depends(github_authorization),
    project: Project = Depends(get_owned_project),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        full_name, html_url, default_branch = normalize_github_repository(
            payload.full_name, payload.html_url, payload.default_branch
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    remote = await verified_repository(full_name, authorization, user)
    await lock_repository(db, full_name)
    existing = await db.scalar(select(Repository).where(Repository.project_id == project.id,
                                                       func.lower(Repository.full_name) == full_name))
    duplicate = await db.scalar(select(Repository).join(Project).where(
        func.lower(Repository.full_name) == full_name.lower(),
        Repository.access_expires_at > func.now(),
        (Repository.project_id == project.id) | Project.owner_id.is_distinct_from(user.id),
    ))
    if duplicate is not None:
        raise HTTPException(status_code=409, detail=f"Repository '{full_name}' is already registered")

    if existing:
        existing.verify_access(remote["id"])
        await db.commit()
        return _serialize_repo(existing)

    repo = Repository(
        project_id=project.id,
        full_name=full_name,
        html_url=html_url,
        default_branch=default_branch,
    )
    repo.verify_access(remote["id"])
    db.add(repo)
    try:
        await db.flush()
        db.add(
            AuditLog(
                user_id=user.id,
                action="repository.attach",
                resource_type="repository",
                resource_id=str(repo.id),
                detail=f"Attached '{full_name}' to '{project.name}'",
            )
        )
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail=f"Repository '{full_name}' is already registered")

    await db.refresh(repo)
    return _serialize_repo(repo)


@router.delete("/{project_id}/repositories/{repo_id}", status_code=204, dependencies=[Depends(require_csrf)])
async def delete_repository(
    repo_id: UUID,
    project: Project = Depends(get_owned_project),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    repo = (
        await db.execute(
            select(Repository).where(Repository.id == repo_id, Repository.project_id == project.id)
        )
    ).scalar_one_or_none()
    if repo is None:
        raise HTTPException(status_code=404, detail="Repository not found")

    db.add(
        AuditLog(
            user_id=user.id,
            action="repository.detach",
            resource_type="repository",
            resource_id=str(repo.id),
            detail=f"Removed '{repo.full_name}' from '{project.name}'",
        )
    )
    if project.vercel_repository == repo.full_name:
        project.vercel_repository = None
    await db.delete(repo)
    await db.commit()
