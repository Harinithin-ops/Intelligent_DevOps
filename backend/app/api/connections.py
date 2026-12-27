"""Manage private read-only provider connections independently of sign-in."""
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import reports
from app.api.deps import get_current_user, get_db, require_csrf
from app.api.docker import as_utc, limit, personal, record
from app.models.auth import DockerFeed, GithubConnection, User, VercelConnection, utcnow
from app.models.projects import Project, Repository
from app.services import docker_hub, provider_consent
from app.services.connection_errors import CredentialRejected

router = APIRouter(prefix="/api/connections", dependencies=[Depends(reports.private)])
csrf = [Depends(require_csrf)]
Provider = Literal["github", "vercel", "hub", "engine"]
MODELS = {"github": GithubConnection, "vercel": VercelConnection,
          "hub": DockerFeed, "engine": DockerFeed}


def describe(provider, row):
    status, message, account, synced = "not connected", None, None, None
    if row:
        synced = as_utc(row.synced_at)
        account = (row.team or "Default workspace") if provider == "vercel" else row.account
        message = row.last_error
        status = "expired" if row.credential_expired else "error" if message else "connected"
        if provider == "vercel" and not synced and not message:
            status, message = "pending", "Saved connection. Test it to record its current status."
        if provider == "hub" and not message and (row.repository_count or 0) > len(row.records):
            message = f"Imported {len(row.records)} of {row.repository_count} repositories. Sign in to access more pages."
        if provider == "engine":
            expiry = as_utc(row.expires_at)
            if not expiry or expiry <= utcnow():
                status, message = "expired", "The collector key expired. Reconnect Docker Desktop."
            elif not synced or synced < expiry - timedelta(hours=8):
                status, message = "pending", "Waiting for the first upload with this key."
            elif utcnow() - synced > timedelta(minutes=3):
                status, message = "error", "No snapshot in three minutes. Check the collector on your computer."
    result = {"provider": provider, "status": status, "account": account, "synced_at": synced, "message": message}
    if provider in ("github", "vercel"):
        result["browser_available"] = provider_consent.available(provider)
    if provider == "github" and result["browser_available"]:
        result["install_url"] = "https://github.com/apps/" + provider_consent.configuration(provider)[0] + "/installations/new"
    return result


async def saved_row(db, user, provider, lock=False):
    key = (user.id, provider) if provider in ("hub", "engine") else user.id
    return await db.get(MODELS[provider], key, with_for_update=lock, populate_existing=lock)


@router.get("")
async def list_connections(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return [describe(provider, await saved_row(db, user, provider)) for provider in MODELS]


@router.get("/{provider}")
async def connection(provider: Provider, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return describe(provider, await saved_row(db, user, provider))


async def github_account(token, user, installation=None):
    if not token:
        raise HTTPException(400, "Enter a GitHub access token.")
    async with reports.client(reports.GH, token) as api:
        profile = await reports.read(api, "/user")
        if not isinstance(profile, dict) or not profile.get("id") or not isinstance(profile.get("login"), str):
            raise HTTPException(502, "GitHub could not verify the account.")
        if user.github_user_id and str(profile["id"]) != user.github_user_id:
            raise HTTPException(403, "Use a token from your linked GitHub account.")
        rows = await reports.read(api, f"/user/installations/{installation}/repositories" if installation else "/user/repos", per_page=1)
        if not isinstance(rows.get("repositories") if installation else rows, list):
            raise HTTPException(502, "GitHub could not list repositories.")
        return profile["login"]


async def expire_repository_access(db, user):
    await db.execute(update(Repository).where(
        Repository.project_id.in_(select(Project.id).where(Project.owner_id == user.id))
    ).values(access_expires_at=None))


@router.put("/github", dependencies=csrf)
async def save_github(authorization: str = Header(""), user: User = Depends(get_current_user),
                      db: AsyncSession = Depends(get_db)):
    personal(user)
    await limit(db, user, "github-connect")
    cipher = reports.connection_cipher()
    account = await github_account(authorization, user)
    encrypted = cipher.encrypt(f"github:{user.id}:{authorization}".encode()).decode()
    await db.scalar(select(User.id).where(User.id == user.id).with_for_update())
    previous = await saved_row(db, user, "github", lock=True)
    if previous and previous.account != account:
        await expire_repository_access(db, user)
    row = await db.merge(GithubConnection(user_id=user.id, account=account, encrypted_token=encrypted,
                                          installation_id=None, encrypted_refresh_token=None, access_expires_at=None,
                                          synced_at=utcnow(), last_error=None, credential_expired=False))
    await db.commit()
    return describe("github", row)


@router.delete("/github", dependencies=csrf)
async def remove_github(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    row = await saved_row(db, user, "github", lock=True)
    if row:
        await expire_repository_access(db, user)
        await db.delete(row)
        await db.commit()
    return describe("github", None)


@router.post("/{provider}/test", dependencies=csrf)
async def test_connection(provider: Provider, user: User = Depends(get_current_user),
                          db: AsyncSession = Depends(get_db)):
    await limit(db, user, "test-" + provider)
    row = await saved_row(db, user, provider, lock=True)
    if not row or provider == "engine":
        return describe(provider, row)
    try:
        if provider == "hub":
            inventory, row.repository_count = await docker_hub.repositories(row)
            record(row, inventory)
        elif provider == "github":
            token = await reports.github_authorization("", user, db)
            row.account = await github_account(token, user, row.installation_id)
        else:
            token = await reports.vercel_authorization("", user, db)
            params = {"teamId" if row.team.startswith("team_") else "slug": row.team} if row.team else {}
            async with reports.client(reports.VC, token) as api:
                data = await reports.read(api, "/v10/projects", limit=1, **params)
                if not isinstance(data, dict) or not isinstance(data.get("projects"), list):
                    raise HTTPException(502, "Vercel could not verify the workspace.")
        row.last_error, row.credential_expired, row.synced_at = None, False, utcnow()
    except HTTPException as exc:
        row.last_error = str(exc.detail)
        row.credential_expired = isinstance(exc, CredentialRejected)
    await db.commit()
    return describe(provider, row)
