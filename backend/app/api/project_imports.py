"""Create IntelliDeploy projects from provider-verified report data."""
import re

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db, require_csrf
from app.api.reports import GH, VC, IDENT, client, private, read, vercel_authorization
from app.models.auth import AuditLog, User
from app.models.projects import Project, Repository
from app.services.repositories import normalize_github_repository, validate_health_url

router = APIRouter(prefix="/api/reports/links", dependencies=[Depends(private)])


@router.get("")
async def links(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rows = await db.execute(
        select(Project.id, Project.name, Project.vercel_project_id, Repository.full_name)
        .outerjoin(Repository, Repository.project_id == Project.id)
        .where(Project.owner_id == user.id)
    )
    result = {}
    for pid, name, vercel, repo in rows:
        if vercel:
            result["vercel/" + vercel] = name
        if repo:
            result["github/" + repo.lower()] = name
    return result


async def attach(db, user, name, description, full_name, branch, vercel=None, url=None):
    normalized = None
    if full_name:
        try:
            normalized = normalize_github_repository(full_name, "https://github.com/" + full_name, branch)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
    # Serialize clicks from multiple tabs without locking during provider requests.
    await db.scalar(select(User.id).where(User.id == user.id).with_for_update())
    owned = select(Project).where(Project.owner_id == user.id)
    if vercel:
        existing = await db.scalar(owned.where(Project.vercel_project_id == vercel))
        if existing:
            return {"name": existing.name}
    attached = None
    project = None
    if vercel and url:
        matches = (await db.scalars(owned.where(
            Project.vercel_project_id.is_(None), Project.health_url.in_([url, url + "/"])
        ).limit(2))).all()
        if len(matches) == 1:
            project = matches[0]
    if normalized:
        attached = await db.scalar(select(Repository).where(Repository.full_name == normalized[0]))
        if attached:
            source = await db.scalar(owned.where(Project.id == attached.project_id))
            if not vercel:
                if not source:
                    raise HTTPException(409, "Repository unavailable for attachment.")
                return {"name": source.name}
            if project is None and source and not source.vercel_project_id:
                project = source
    if project is None:
        project = Project(owner_id=user.id, name=name[:120], description=(description or "")[:500] or None,
                          environment="production" if vercel else "staging")
        db.add(project)
    if vercel:
        project.vercel_project_id = vercel
        project.vercel_repository = normalized[0] if normalized else None
        if not project.health_url:
            project.health_url = url
    try:
        await db.flush()
        if normalized and not attached:
            db.add(Repository(project_id=project.id, full_name=normalized[0],
                              html_url=normalized[1], default_branch=normalized[2]))
        db.add(AuditLog(user_id=user.id, action="project.connect", resource_type="project",
                        resource_id=str(project.id), detail=f"Connected {vercel or full_name}"))
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "Project link changed. Refresh and try again.") from None
    return {"name": project.name}


@router.post("/github/{owner}/{repo}", dependencies=[Depends(require_csrf)])
async def connect_github(owner: str, repo: str, authorization: str = Header(""),
                         user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    if not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", f"{owner}/{repo}") or repo in (".", ".."):
        raise HTTPException(400, "Invalid repository")
    async with client(GH, authorization) as api:
        row = await read(api, f"/repos/{owner}/{repo}")
    return await attach(db, user, row["name"], row.get("description"), row["full_name"], row["default_branch"])


@router.post("/vercel/{project_id}", dependencies=[Depends(require_csrf)])
async def connect_vercel(project_id: str, team: str = Query(pattern=IDENT),
                         authorization: str = Depends(vercel_authorization),
                         user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    if not re.fullmatch(IDENT, project_id) or len(project_id) > 128:
        raise HTTPException(400, "Invalid project")
    async with client(VC, authorization) as api:
        row = await read(api, "/v9/projects/" + project_id, teamId=team)
    if row.get("id") != project_id or row.get("accountId") != team:
        raise HTTPException(404, "Project not found in the selected workspace")
    link = row.get("link") or {}
    full_name = None
    if link.get("type") == "github" and link.get("org") and link.get("repo"):
        full_name = f"{link['org']}/{link['repo']}"
    production = (row.get("targets") or {}).get("production") or {}
    domains = production.get("alias") or []
    host = next((d for d in domains if re.fullmatch(r"[a-zA-Z0-9-]+\.vercel\.app", d)), None)
    url = validate_health_url("https://" + host, allow_private_in_dev=False) if host else None
    return await attach(db, user, row["name"], row.get("description") or row.get("framework"),
                        full_name, link.get("productionBranch") or "main", project_id, url)
