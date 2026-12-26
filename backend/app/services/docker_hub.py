"""Read-only Docker Hub access. Never follow provider pagination URLs with credentials."""
from __future__ import annotations

import re
from contextlib import asynccontextmanager

import httpx
from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException

from app.core.config import get_settings
from app.models.auth import DockerFeed
from app.services.connection_errors import CredentialRejected

HUB = "https://hub.docker.com"
NAMESPACE = r"^[a-z0-9][a-z0-9_-]{0,63}$"
REPO = r"^[a-z0-9][a-z0-9_.-]{0,254}$"


def cipher():
    settings = get_settings()
    try:
        return Fernet((settings.docker_connection_key or settings.vercel_connection_key).strip().encode())
    except ValueError:
        raise HTTPException(503, "Set a Docker connection key on the server or use public import.") from None


def binding(feed: DockerFeed) -> str:
    return f"docker-hub:{feed.user_id}:{feed.account}:{feed.namespace}:"


def protect(feed: DockerFeed, authorization: str) -> None:
    if not re.fullmatch(r"Bearer dckr_pat_[A-Za-z0-9_-]{8,512}", authorization):
        raise HTTPException(400, "Enter a Docker Hub personal access token starting with dckr_pat_.")
    feed.encrypted_token = cipher().encrypt((binding(feed) + authorization[7:]).encode()).decode()


def secret(feed: DockerFeed) -> str:
    try:
        raw = cipher().decrypt(feed.encrypted_token.encode()).decode()
        if not raw.startswith(binding(feed)):
            raise InvalidToken()
        return raw[len(binding(feed)):]
    except (InvalidToken, ValueError):
        raise HTTPException(409, "Reconnect Docker Hub to replace the unreadable token.") from None


class PublicPageLimit(HTTPException):
    pass


async def request(api: httpx.AsyncClient, path: str, **kwargs) -> dict:
    try:
        result = await api.request("POST" if "json" in kwargs else "GET", path, **kwargs)
        if result.status_code == 429:
            raise HTTPException(429, "Docker Hub rate limit reached. Try again later.")
        if result.status_code == 403 and "pagination offset too large" in result.text:
            raise PublicPageLimit(403, "Docker Hub requires sign-in to view more pages.")
        if result.status_code == 401:
            raise CredentialRejected()
        if result.status_code in (400, 403, 404):
            raise HTTPException(403, "Check your Docker ID, namespace and token permissions.")
        if result.is_success:
            data = result.json()
            if isinstance(data, dict):
                return data
    except (ValueError, httpx.HTTPError):
        pass
    raise HTTPException(502, "Docker Hub did not return valid records. Try again shortly.")


@asynccontextmanager
async def hub(feed: DockerFeed):
    async with httpx.AsyncClient(base_url=HUB, timeout=10, follow_redirects=False, trust_env=False) as api:
        if feed.encrypted_token:
            result = await request(api, "/v2/auth/token", json={"identifier": feed.account, "secret": secret(feed)})
            token = result.get("access_token")
            if not isinstance(token, str) or not re.fullmatch(r"[!-~]{1,16384}", token):
                raise HTTPException(502, "Docker Hub did not confirm sign-in.")
            api.headers["Authorization"] = "Bearer " + token
        yield api


def items(data: dict) -> list[dict]:
    rows = data.get("results")
    if not isinstance(rows, list) or not all(isinstance(r, dict) and isinstance(r.get("name"), str) for r in rows):
        raise HTTPException(502, "Docker Hub returned an incomplete inventory.")
    return rows


async def repositories(feed: DockerFeed) -> tuple[list[dict], int]:
    found = {}
    async with hub(feed) as api:
        page = 1
        while True:
            previous_count = len(found)
            try:
                data = await request(api, f"/v2/namespaces/{feed.namespace}/repositories",
                                     params={"page_size": 100, "page": page, "ordering": "name"})
            except PublicPageLimit:
                if page == 1 or feed.encrypted_token:
                    raise
                return sorted(found.values(), key=lambda r: r["name"]), count
            count = data.get("count", len(found))
            for repo in items(data):
                name = repo["name"]
                if (not re.fullmatch(REPO, name) or repo.get("namespace") != feed.namespace
                        or (repo.get("is_private") and not feed.encrypted_token)):
                    raise HTTPException(502, "Docker Hub returned an unexpected repository.")
                found[name] = {"id": name, "name": name, "kind": "repository",
                               "visibility": "private" if repo.get("is_private") else "public",
                               "pulls": repo.get("pull_count"), "stars": repo.get("star_count"),
                               "updated": repo.get("last_updated")}
            if not data.get("next"):
                count = data.get("count", len(found))
                if not isinstance(count, int) or count < len(found) or (not data.get("next") and count != len(found)):
                    raise HTTPException(502, "The inventory changed while importing. Refresh to retry.")
                return sorted(found.values(), key=lambda r: r["name"]), count
            if len(found) == previous_count:
                raise HTTPException(502, "Docker Hub repeated an inventory page. Try again later.")
            page += 1


async def tags(feed: DockerFeed, repo: str, page: int) -> dict:
    if not re.fullmatch(REPO, repo) or not any(r["name"] == repo for r in feed.records):
        raise HTTPException(404, "Select an imported Docker repository.")
    async with hub(feed) as api:
        data = await request(api, f"/v2/namespaces/{feed.namespace}/repositories/{repo}/tags",
                             params={"page": page, "page_size": 20})
    return {"next": bool(data.get("next")), "count": data.get("count"), "items": [
        {"id": tag["name"], "name": tag["name"], "digest": tag.get("digest"),
         "bytes": tag.get("full_size"), "pushed": tag.get("tag_last_pushed") or tag.get("last_updated"),
         "platforms": sorted({f"{i['os']}/{i['architecture']}" for i in (tag.get("images") or [])
                              if isinstance(i, dict) and i.get("os") and i.get("architecture")})}
        for tag in items(data)
    ]}
