import secrets
from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db, get_owned_project, require_csrf
from app.core.config import get_settings
from app.models.auth import User
from app.models.devops import DeliveryEvent
from app.models.projects import Project, Repository
from app.services.delivery_timeline import sync_project

router = APIRouter(prefix="/api/delivery", tags=["delivery"])


@router.post("/scheduled")
async def scheduled(authorization: str = Header(""), db: AsyncSession = Depends(get_db)):
    secret = get_settings().uptime_scheduler_secret
    if len(secret) < 32 or not secrets.compare_digest(authorization.encode(), ("Bearer " + secret).encode()):
        raise HTTPException(401, "Scheduler authentication required.")
    ids = (await db.scalars(select(Project.id).where(Project.owner_id.is_not(None)))).all()
    checked = 0
    for project_id in ids:
        project = await db.scalar(select(Project).where(Project.id == project_id).with_for_update()
                                  .execution_options(populate_existing=True))
        if not project:
            continue
        last = project.delivery_synced_at
        if last and (last if last.tzinfo else last.replace(tzinfo=timezone.utc)) > datetime.now(timezone.utc) - timedelta(minutes=4):
            await db.commit()
            continue
        user = await db.get(User, project.owner_id)
        if user and user.is_active:
            await sync_project(db, project, user)
            checked += 1
        else:
            await db.commit()
    return {"checked": checked}


@router.get("/{project_id}")
async def timeline(project_id: UUID, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    project = await get_owned_project(project_id, user=user, db=db)
    verified = select(Repository.id).where(Repository.project_id == project.id,
                                          Repository.access_expires_at > datetime.now(timezone.utc))
    rows = (await db.scalars(select(DeliveryEvent).where(DeliveryEvent.project_id == project.id,
                             (DeliveryEvent.repository_id.is_(None)) | DeliveryEvent.repository_id.in_(verified))
                             .order_by(DeliveryEvent.occurred_at.desc()).limit(200))).all()
    return {"synced_at": project.delivery_synced_at, "events": [
        {"key": r.event_key, "stage": r.stage, "status": r.status, "title": r.title,
         "commit_sha": r.commit_sha, "deployment_id": r.deployment_id, "url": r.url,
         "duration_seconds": r.duration_seconds, "occurred_at": r.occurred_at} for r in rows]}


@router.post("/{project_id}/sync", dependencies=[Depends(require_csrf)])
async def sync(project_id: UUID, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await get_owned_project(project_id, user=user, db=db)
    project = await db.scalar(select(Project).where(Project.id == project_id, Project.owner_id == user.id)
                              .with_for_update().execution_options(populate_existing=True))
    last = project.delivery_synced_at
    if last and (last if last.tzinfo else last.replace(tzinfo=timezone.utc)) > datetime.now(timezone.utc) - timedelta(seconds=60):
        return {"skipped": True, "errors": []}
    return {"skipped": False, "errors": await sync_project(db, project, user)}
