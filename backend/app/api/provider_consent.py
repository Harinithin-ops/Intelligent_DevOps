"""Connect providers without creating or linking an IntelliDeploy login."""
import base64
import hashlib
import re
import secrets
from datetime import timedelta
from typing import Literal
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import RedirectResponse
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import reports
from app.api.connections import expire_repository_access
from app.api.deps import get_current_user, get_db, require_csrf
from app.api.docker import limit, personal
from app.core.config import get_settings
from app.models.auth import GithubConnection, ProviderConsent, User, VercelConnection, utcnow
from app.services import provider_consent as provider_api

Provider = Literal["github", "vercel"]
router = APIRouter(prefix="/api/connections", dependencies=[Depends(reports.private)])


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


@router.post("/{provider}/authorize", dependencies=[Depends(require_csrf)])
async def authorize(provider: Provider, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    personal(user)
    await limit(db, user, provider + "-authorize")
    slug, client_id, _, callback = provider_api.configuration(provider)
    if provider == "github":
        reports.connection_cipher()
    state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    await db.execute(delete(ProviderConsent).where(ProviderConsent.expires_at <= utcnow()))
    db.add(ProviderConsent(digest=digest(state), user_id=user.id, provider=provider,
                           verifier=verifier, expires_at=utcnow() + timedelta(minutes=10)))
    await db.commit()
    params = {"state": state}
    if provider == "github":
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        params.update(client_id=client_id, redirect_uri=callback, code_challenge=challenge, code_challenge_method="S256")
        url = "https://github.com/login/oauth/authorize"
    else:
        params.update(source="external")
        url = f"https://vercel.com/integrations/{slug}/new"
    return {"url": url + "?" + urlencode(params)}


@router.get("/{provider}/callback")
async def callback(provider: Provider, state: str = Query("", max_length=128), code: str = Query("", max_length=2048),
                   installation_id: str = Query("", max_length=128),
                   user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    personal(user)
    if not state and provider == "github":
        # The provider's installation shortcut can return without an IntelliDeploy state.
        # Never exchange that code. Start an explicit, state-bound authorization instead.
        return return_to_connections(provider, "authorize-install")
    verifier = await db.scalar(delete(ProviderConsent).where(
        ProviderConsent.digest == digest(state), ProviderConsent.user_id == user.id,
        ProviderConsent.provider == provider, ProviderConsent.expires_at > utcnow(),
    ).returning(ProviderConsent.verifier))
    if not verifier:
        raise HTTPException(403, "Invalid or expired approval. Start again in Connections.")
    await db.commit()
    _, _, _, redirect_uri = provider_api.configuration(provider)
    result = "cancelled"
    if code:
        try:
            if provider == "github":
                await save_github(db, user, code, redirect_uri, verifier, installation_id)
            else:
                await save_vercel(db, user, code, redirect_uri)
            result = "connected"
        except HTTPException as exc:
            await db.rollback()
            result = "install-required" if provider == "github" and exc.status_code == 409 else "failed"
    return return_to_connections(provider, result)


def return_to_connections(provider, result):
    origin = get_settings().cors_origin_list[0]
    return RedirectResponse(origin + "/settings?" + urlencode({"tab": "connections", "provider": provider, "result": result}),
                            status_code=303, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


async def save_github(db, user, code, callback_url, verifier, claimed_installation):
    data = await provider_api.exchange("github", code=code, redirect_uri=callback_url, code_verifier=verifier)
    token = provider_api.bearer(data)
    async with reports.client(reports.GH, token) as api:
        profile = await reports.read(api, "/user")
        visible = await reports.read(api, "/user/installations", per_page=100)
    if (not isinstance(profile.get("id"), int) or not isinstance(profile.get("login"), str)
            or (user.github_user_id and str(profile["id"]) != user.github_user_id)):
        raise HTTPException(403, "Authorize the linked GitHub identity.")
    if not isinstance(visible, dict) or visible.get("total_count", 0) > 100:
        raise HTTPException(409, "Choose a GitHub account with one installation.")
    installations = {str(item["id"]) for item in visible.get("installations", [])
                     if isinstance(item.get("id"), int) and not item.get("suspended_at")}
    if claimed_installation and claimed_installation not in installations:
        raise HTTPException(403, "GitHub did not confirm access to this installation.")
    if not installations or (not claimed_installation and len(installations) != 1):
        raise HTTPException(409, "Install the GitHub App on one authorized account, then reconnect.")
    selected = claimed_installation or next(iter(installations))
    row = GithubConnection(user_id=user.id, account=profile["login"], installation_id=selected,
                           synced_at=utcnow(), last_error=None, credential_expired=False)
    provider_api.store_github_tokens(row, data, reports.connection_cipher())
    await db.scalar(select(User.id).where(User.id == user.id).with_for_update())
    await expire_repository_access(db, user)
    await db.merge(row)
    await db.commit()


async def save_vercel(db, user, code, callback_url):
    data = await provider_api.exchange("vercel", grant_type="authorization_code", code=code, redirect_uri=callback_url)
    installation, team = data.get("installation_id"), data.get("team_id")
    if (not isinstance(installation, str) or not re.fullmatch(r"icfg_[A-Za-z0-9]{1,120}", installation)
            or (team is not None and (not isinstance(team, str) or not re.fullmatch(r"team_[A-Za-z0-9]{1,120}", team)))):
        raise HTTPException(403, "Vercel did not confirm the installed workspace.")
    token = await provider_api.vercel_installation_token(installation)
    async with reports.client(reports.VC, token) as api:
        result = await reports.read(api, "/v10/projects", limit=1, **({"teamId": team} if team else {}))
    if not isinstance(result.get("projects"), list):
        raise HTTPException(502, "Vercel could not verify project access.")
    await db.merge(VercelConnection(user_id=user.id, team=team or "", installation_id=installation,
                                    encrypted_token="", synced_at=utcnow(), last_error=None, credential_expired=False))
    await db.commit()
