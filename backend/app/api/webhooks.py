from __future__ import annotations

import json
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from sqlalchemy import desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db, require_csrf
from app.core.config import get_settings
from app.models.auth import User
from app.models.projects import Project, Repository, WebhookEvent
from app.schemas.webhooks import PaginatedWebhookEvents, WebhookEventOut
from app.services.github_webhooks import process_webhook_event, verify_github_signature

router = APIRouter(prefix="/api/webhooks", tags=["webhooks"])


def _serialize_event(ev: WebhookEvent) -> WebhookEventOut:
    return WebhookEventOut(
        id=str(ev.id),
        delivery_id=ev.delivery_id,
        event_type=ev.event_type,
        repository=ev.repository,
        project_id=str(ev.project_id) if ev.project_id else None,
        action=ev.action,
        actor=ev.actor,
        branch=ev.branch,
        commit_sha=ev.commit_sha,
        summary=ev.summary,
        status=ev.status,
        error_message=ev.error_message,
        received_at=ev.received_at,
        processed_at=ev.processed_at,
    )


@router.post("/github")
async def github_webhook(
    request: Request,
    x_hub_signature_256: str = Header(default=""),
    x_github_event: str = Header(default=""),
    x_github_delivery: str = Header(default=""),
    db: AsyncSession = Depends(get_db),
):
    secret = get_settings().github_webhook_secret
    if not secret:
        raise HTTPException(status_code=503, detail="GitHub webhook secret is not configured")

    body = await request.body()
    if not verify_github_signature(secret, body, x_hub_signature_256):
        raise HTTPException(status_code=401, detail="Invalid webhook signature")

    if not x_github_delivery or not x_github_event:
        raise HTTPException(status_code=400, detail="Missing GitHub delivery headers")

    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="Invalid JSON payload")

    prior = (
        await db.execute(select(WebhookEvent).where(WebhookEvent.delivery_id == x_github_delivery))
    ).scalar_one_or_none()
    if prior is not None:
        return {
            "accepted": True,
            "duplicate": True,
            "delivery": x_github_delivery,
            "status": prior.status,
        }

    repo_name = (payload.get("repository") or {}).get("full_name")
    event = WebhookEvent(
        delivery_id=x_github_delivery,
        event_type=x_github_event,
        repository=repo_name.strip().lower() if isinstance(repo_name, str) and repo_name.strip() else None,
        payload=payload,
        status="received",
    )
    db.add(event)
    await db.flush()
    await process_webhook_event(db, event)
    await db.commit()

    return {
        "accepted": True,
        "duplicate": False,
        "event": x_github_event,
        "delivery": x_github_delivery,
        "status": event.status,
        "summary": event.summary,
    }


@router.get("/events", response_model=PaginatedWebhookEvents)
async def list_webhook_events(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    project_id: UUID | None = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    owned_projects = (
        await db.execute(select(Project.id).where(Project.owner_id == user.id))
    ).scalars().all()
    if not owned_projects:
        return PaginatedWebhookEvents(items=[], total=0, limit=limit, offset=offset)

    if project_id is not None and project_id not in owned_projects:
        raise HTTPException(status_code=404, detail="Project not found")

    target_project_ids = [project_id] if project_id is not None else list(owned_projects)
    owned_repos = (
        await db.execute(
            select(func.lower(Repository.full_name)).where(Repository.project_id.in_(target_project_ids))
        )
    ).scalars().all()

    filters = [WebhookEvent.project_id.in_(target_project_ids)]
    if owned_repos:
        filters.append(func.lower(WebhookEvent.repository).in_(owned_repos))
    scope = or_(*filters)

    total = (await db.execute(select(func.count(WebhookEvent.id)).where(scope))).scalar_one()
    rows = (
        await db.execute(
            select(WebhookEvent)
            .where(scope)
            .order_by(desc(WebhookEvent.received_at))
            .limit(limit)
            .offset(offset)
        )
    ).scalars().all()

    return PaginatedWebhookEvents(
        items=[_serialize_event(ev) for ev in rows],
        total=int(total),
        limit=limit,
        offset=offset,
    )


@router.post("/events/{event_id}/reprocess", response_model=WebhookEventOut, dependencies=[Depends(require_csrf)])
async def reprocess_webhook_event(
    event_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    event = await db.get(WebhookEvent, event_id)
    if event is None:
        raise HTTPException(status_code=404, detail="Webhook event not found")

    owned_projects = set(
        (await db.execute(select(Project.id).where(Project.owner_id == user.id))).scalars().all()
    )
    owned_repos = set(
        (
            await db.execute(
                select(func.lower(Repository.full_name)).where(Repository.project_id.in_(owned_projects))
            )
        ).scalars().all()
        if owned_projects
        else []
    )
    if (event.project_id not in owned_projects) and (
        not event.repository or event.repository.lower() not in owned_repos
    ):
        raise HTTPException(status_code=404, detail="Webhook event not found")

    await process_webhook_event(db, event)
    await db.commit()
    await db.refresh(event)
    return _serialize_event(event)
