from __future__ import annotations

from collections.abc import AsyncGenerator
from datetime import datetime, timezone
from uuid import UUID

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

import app.core.database as db_module
from app.core.security import SESSION_COOKIE_NAME, decode_session_token, verify_csrf_request
from app.models.auth import User, UserSession
from app.models.projects import Project


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with db_module.SessionLocal() as session:
        yield session


def require_csrf(request: Request) -> None:
    ok, reason = verify_csrf_request(request)
    if not ok:
        raise HTTPException(status_code=403, detail=reason)


async def get_current_user(request: Request, db: AsyncSession = Depends(get_db)) -> User:
    token = request.cookies.get(SESSION_COOKIE_NAME, "")
    claims = decode_session_token(token)
    if not claims:
        raise HTTPException(status_code=401, detail="Sign in required")

    try:
        user_id = UUID(str(claims["sub"]))
        jti = str(claims["jti"])
    except (ValueError, KeyError):
        raise HTTPException(status_code=401, detail="Sign in required")

    now = datetime.now(timezone.utc)
    session_row = (
        await db.execute(
            select(UserSession).where(UserSession.jti == jti, UserSession.user_id == user_id)
        )
    ).scalar_one_or_none()
    if session_row is None or session_row.revoked_at is not None:
        raise HTTPException(status_code=401, detail="Sign in required")

    exp = session_row.expires_at if session_row.expires_at.tzinfo else session_row.expires_at.replace(tzinfo=timezone.utc)
    if exp <= now:
        raise HTTPException(status_code=401, detail="Session expired")

    user = await db.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="Sign in required")
    return user


async def get_owned_project(
    project_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Project:
    project = (
        await db.execute(
            select(Project).where(Project.id == project_id, Project.owner_id == user.id)
        )
    ).scalar_one_or_none()
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return project
