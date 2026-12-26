"""Create IntelliDeploy projects from provider-verified report data."""
import re
from uuid import UUID
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db, get_owned_project, require_csrf
from app.api.reports import VC, IDENT, client, private, read, projects, vercel_authorization, verified_repository, github_authorization
from app.models.auth import AuditLog, User, VercelConnection
from app.models.projects import Project, Repository
from app.services.repositories import lock_repository, normalize_github_repository, validate_health_url

router = APIRouter(prefix="/api/reports/links", dependencies=[Depends(private)])


@router.get("")
async def links(status: bool = False, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rows = await db.execute(
        select(Project.id, Project.name, Project.vercel_project_id, Project.vercel_repository, Repository.full_name)
        .outerjoin(Repository, Repository.project_id == Project.id)
        .where(Project.owner_id == user.id)
        .order_by(Project.created_at, Project.id)
    )
    result = {}
    for pid, name, vercel, source, repo in rows:
        if vercel:
            key = "vercel/" + vercel
            if status:
                entry = result.setdefault(key, {"name": name, "github_linked": False})
                if source and repo and source.lower() == repo.lower():
                    entry["github_linked"] = True
            else:
                result[key] = name
        if repo:
            result.setdefault("github/" + repo.lower(), {"name": name, "github_linked": True} if status else name)
    return result


async def attach(db, user, name, description, full_name, branch, vercel=None, url=None, repair_id=None, *, github_id=None):
    normalized = None
    if full_name:
        if not github_id:
            raise HTTPException(403, "Verify repository access first.")
        try:
            normalized = normalize_github_repository(full_name, "https://github.com/" + full_name, branch)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
    # Serialize clicks from multiple tabs without locking during provider requests.
    await db.scalar(select(User.id).where(User.id == user.id).with_for_update())
    owned = select(Project).where(Project.owner_id == user.id)
    project = await db.scalar(owned.where(Project.vercel_project_id == vercel)) if vercel else None
    if repair_id:
        original = await db.scalar(owned.where(Project.id == repair_id).execution_options(populate_existing=True))
        if not original or (project and project.id != repair_id) or (
            original.vercel_project_id and original.vercel_project_id != vercel
        ):
            return {"updated": False}
        project = original
    if project is None and vercel and url:
        matches = (await db.scalars(owned.where(
            Project.vercel_project_id.is_(None), Project.health_url.in_([url, url + "/"])
        ).limit(2))).all()
        if len(matches) == 1:
            project = matches[0]
    attached = []
    if normalized:
        await lock_repository(db, normalized[0])
        attached = (await db.scalars(select(Project).join(Repository).where(
            Repository.full_name == normalized[0],
            (Project.owner_id == user.id) | (Repository.access_expires_at > func.now()),
        ).order_by(Project.created_at, Project.id))).all()
        if any(p.owner_id != user.id for p in attached):
            raise HTTPException(409, "Repository unavailable for attachment.")
        if project is None:
            project = next((p for p in attached if not vercel or not p.vercel_project_id), None)
    if project is None:
        project = Project(owner_id=user.id, name=name[:120], description=(description or "")[:500] or None,
                          environment="production" if vercel else "staging")
        db.add(project)
    if vercel:
        project.vercel_project_id = vercel
        if normalized:
            project.vercel_repository = normalized[0]
    if not project.description and description:
        project.description = description[:500]
    if not project.health_url:
        project.health_url = url
    try:
        await db.flush()
        if normalized and project in attached:
            existing = await db.scalar(select(Repository).where(Repository.project_id == project.id,
                                                                Repository.full_name == normalized[0]))
            existing.verify_access(github_id)
        if normalized and project not in attached:
            repo = Repository(project_id=project.id, full_name=normalized[0],
                              html_url=normalized[1], default_branch=normalized[2])
            repo.verify_access(github_id)
            db.add(repo)
        db.add(AuditLog(user_id=user.id, action="project.connect", resource_type="project",
                        resource_id=str(project.id), detail=f"Connected {vercel or full_name}"))
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "Project link changed. Refresh and try again.") from None
    return {"name": project.name, "health_url": project.health_url,
            "github_url": normalized[1] if normalized else None}


def website(*candidates):
    for value in candidates:
        if not isinstance(value, str) or not value.strip():
            continue
        url = value.strip()
        if "://" not in url:
            url = "https://" + url
        try:
            parsed = urlsplit(url)
            if (parsed.username is not None or not parsed.hostname or "." not in parsed.hostname
                    or len(url) > 500 or any(c.isspace() for c in url) or "\\" in url):
                continue
            return validate_health_url(url, allow_private_in_dev=False)
        except ValueError:
            continue
    return None


def production_details(row):
    production = (row.get("targets") or {}).get("production") or {}
    meta = production.get("meta") or {}
    link = row.get("link") or {}
    full_name = None
    if link.get("type") == "github" and link.get("org") and link.get("repo"):
        full_name = f"{link['org']}/{link['repo']}"
    elif not link and meta.get("githubCommitOrg") and meta.get("githubCommitRepo"):
        full_name = f"{meta['githubCommitOrg']}/{meta['githubCommitRepo']}"
    url = website(*(production.get("alias") or []), production.get("url"))
    return full_name, link.get("productionBranch") or meta.get("githubCommitRef") or "main", url


@router.post("/repair/{project_id}", dependencies=[Depends(require_csrf)])
async def repair(project_id: UUID, x_github_authorization: str = Header(""), user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    project = await get_owned_project(project_id, user=user, db=db)
    saved = await db.get(VercelConnection, user.id)
    if not project.vercel_project_id:
        imported = await db.scalar(select(AuditLog.id).where(
            AuditLog.user_id == user.id, AuditLog.resource_id == str(project_id),
            AuditLog.action == "project.connect").limit(1))
        repos = (await db.scalars(select(Repository).where(Repository.project_id == project_id))).all()
        if not imported or project.health_url or len(repos) != 1:
            return {"updated": False}
        owner, repo = repos[0].full_name.split("/")
        return await github_details(owner, repo, await github_authorization(x_github_authorization, user, db), user, db, project_id)
    if not saved:
        return {"updated": False}
    team = saved.team
    params = {"teamId" if team.startswith("team_") else "slug": team} if team else {}
    async with client(VC, await vercel_authorization("", user, db)) as api:
        row = await read(api, "/v9/projects/" + project.vercel_project_id, **params)
    if row.get("id") != project.vercel_project_id:
        raise HTTPException(404, "Deployment source not found")
    source, branch, url = production_details(row)
    remote = await verified_repository(source, await github_authorization(x_github_authorization, user, db), user) if source and project.vercel_repository else {}
    await attach(db, user, row["name"], row.get("description") or row.get("framework"),
                 source if project.vercel_repository else None, branch, project.vercel_project_id,
                 url, repair_id=project_id, github_id=remote.get("id"))
    return {"updated": True}


@router.post("/github/{owner}/{repo}", dependencies=[Depends(require_csrf)])
async def connect_github(owner: str, repo: str, authorization: str = Depends(github_authorization),
                         user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await github_details(owner, repo, authorization, user, db)


async def github_details(owner, repo, authorization, user, db, repair_id=None):
    if not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", f"{owner}/{repo}") or repo in (".", ".."):
        raise HTTPException(400, "Invalid repository")
    row = await verified_repository(f"{owner}/{repo}", authorization, user)
    url = website(row.get("homepage"))
    saved = await db.get(VercelConnection, user.id)
    vercel_id = None
    if saved and row.get("id"):
        try:
            bearer = await vercel_authorization("", user, db)
            matches = await projects(row["id"], saved.team, bearer)
            if len(matches) == 1:
                match = matches[0]
                async with client(VC, bearer) as api:
                    details = await read(api, "/v9/projects/" + match["id"], teamId=match["accountId"])
                source, _, production_url = production_details(details)
                if (details.get("id") == match["id"] and source and
                        source.lower() == row["full_name"].lower()):
                    vercel_id = match["id"]
                    url = production_url or url
        except HTTPException:
            # An expired optional connection must not block a GitHub import.
            pass
    if repair_id and not url and not vercel_id:
        return {"updated": False}
    result = await attach(db, user, row["name"], row.get("description"), row["full_name"],
                          row["default_branch"], vercel_id, url, repair_id=repair_id, github_id=row["id"])
    return {"updated": "name" in result} if repair_id else result


@router.post("/vercel/{project_id}", dependencies=[Depends(require_csrf)])
async def connect_vercel(project_id: str, team: str = Query(pattern=IDENT),
                         target: UUID | None = None, x_github_authorization: str = Header(""),
                         allow_without_github: bool = False,
                         authorization: str = Depends(vercel_authorization),
                         user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    if not re.fullmatch(IDENT, project_id) or len(project_id) > 128:
        raise HTTPException(400, "Invalid project")
    async with client(VC, authorization) as api:
        row = await read(api, "/v9/projects/" + project_id, teamId=team)
    if row.get("id") != project_id or row.get("accountId") != team:
        raise HTTPException(404, "Project not found in the selected workspace")
    full_name, branch, url = production_details(row)
    remote = {}
    github_pending = False
    if full_name:
        try:
            remote = await verified_repository(
                full_name, await github_authorization(x_github_authorization, user, db), user
            )
        except HTTPException as exc:
            if not allow_without_github or exc.status_code not in (403, 409, 429, 502, 503):
                raise
            # Import the authorized deployment without storing an unverified repository link.
            full_name = None
            github_pending = True
    result = await attach(db, user, row["name"], row.get("description") or row.get("framework"),
                        full_name, branch, project_id, url, repair_id=target, github_id=remote.get("id"))
    if result.get("updated") is False:
        raise HTTPException(409, "This project already has a different Vercel link.")
    return {**result, "github_pending": github_pending}
