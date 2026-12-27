"""Server-side authorization and token renewal for provider connections."""
import re
from datetime import timedelta
from urllib.parse import urlsplit

import httpx
from fastapi import HTTPException

from app.core.config import get_settings
from app.models.auth import utcnow
from app.services.connection_errors import CredentialRejected

GITHUB_TOKEN = "https://github.com/login/oauth/access_token"
VERCEL_TOKEN = "https://api.vercel.com/v2/oauth/access_token"


def configuration(provider):
    cfg = get_settings()
    prefix = "github_connect" if provider == "github" else "vercel_integration"
    slug = cfg.github_connect_app_slug if provider == "github" else cfg.vercel_integration_slug
    client_id, secret, callback = (getattr(cfg, f"{prefix}_{key}") for key in ("client_id", "client_secret", "callback_url"))
    parsed = urlsplit(callback)
    safe_origin = parsed.scheme == "https" or (
        cfg.app_env != "production" and parsed.scheme == "http" and parsed.hostname in ("localhost", "127.0.0.1")
    )
    if (not slug or not re.fullmatch(r"[a-zA-Z0-9_-]+", slug) or not client_id or not secret
            or not safe_origin or not parsed.hostname or parsed.username is not None
            or parsed.query or parsed.fragment or parsed.path != f"/api/connections/{provider}/callback"):
        raise HTTPException(503, f"{provider.capitalize()} browser authorization is not configured.")
    return slug, client_id, secret, callback


def available(provider):
    try:
        configuration(provider)
        return True
    except (HTTPException, ValueError):
        return False


async def exchange(provider, **fields):
    _, client_id, secret, _ = configuration(provider)
    url = GITHUB_TOKEN if provider == "github" else VERCEL_TOKEN
    try:
        async with httpx.AsyncClient(timeout=10, follow_redirects=False) as api:
            response = await api.post(url, data={"client_id": client_id, "client_secret": secret, **fields},
                                      headers={"Accept": "application/json"})
        if response.status_code in (400, 401, 403):
            raise CredentialRejected()
        if not response.is_success:
            raise HTTPException(502, "Provider token service is unavailable. Try again.")
        data = response.json()
    except (httpx.HTTPError, ValueError):
        raise HTTPException(502, "Provider token service is unavailable. Try again.") from None
    if not isinstance(data, dict) or data.get("error"):
        raise CredentialRejected()
    return data


def bearer(data):
    token = data.get("access_token")
    if not isinstance(token, str) or not re.fullmatch(r"[!-~]{1,2048}", token):
        raise CredentialRejected()
    return "Bearer " + token


def store_github_tokens(row, data, cipher):
    refresh = data.get("refresh_token")
    expires = data.get("expires_in")
    if (not isinstance(refresh, str) or not re.fullmatch(r"[!-~]{1,2048}", refresh)
            or type(expires) is not int or not 0 < expires <= 28800):
        raise CredentialRejected()
    token = bearer(data)
    row.encrypted_token = cipher.encrypt(f"github:{row.user_id}:{token}".encode()).decode()
    row.encrypted_refresh_token = cipher.encrypt(f"github-refresh:{row.user_id}:{refresh}".encode()).decode()
    row.access_expires_at = utcnow() + timedelta(seconds=expires)
    return token


async def vercel_installation_token(installation_id):
    data = await exchange("vercel", grant_type="client_credentials", installation_id=installation_id)
    if data.get("installation_id") != installation_id or type(data.get("expires_in")) is not int or not 0 < data["expires_in"] <= 3600:
        raise CredentialRejected()
    return bearer(data)
