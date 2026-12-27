"""GitHub and Vercel reports with optional per-user Vercel credentials."""
import asyncio
import json
import re
from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import UUID

import httpx
from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db, get_owned_project, require_csrf
from app.core.config import get_settings
from app.services.connection_errors import CredentialRejected
from app.services import provider_consent
from app.models.auth import User, GithubConnection, VercelConnection, utcnow


def private(response: Response):
    response.headers["Cache-Control"] = "private, no-store"


router = APIRouter(prefix="/api/reports", dependencies=[Depends(get_current_user), Depends(private)])
GH = "https://api.github.com"
VC = "https://api.vercel.com"
IDENT = r"^[a-zA-Z0-9_-]+$"


def client(origin, auth):
    if auth and not re.fullmatch(r"Bearer [!-~]{1,2048}", auth):
        raise HTTPException(400, "Invalid token format")
    if origin == VC and not auth:
        raise HTTPException(400, "Connect Vercel first")
    return httpx.AsyncClient(base_url=origin, headers={"Authorization": auth} if auth else {},
                             timeout=10, follow_redirects=False)


def check(response):
    if response.status_code == 429 or (response.headers.get("x-ratelimit-remaining") == "0" and response.is_error):
        raise HTTPException(429, "Provider rate limit reached. Try again later.")
    if response.status_code == 401:
        raise CredentialRejected()
    if response.status_code in (403, 404):
        raise HTTPException(403, "Check the token, resource name and access permissions.")
    if not response.is_success:
        raise HTTPException(502, "Provider could not return these records.")


async def read(api, path, **params):
    try:
        res = await api.get(path, params=params)
        if res.status_code == 409 and path.endswith("/commits"):
            return []  # GitHub returns a conflict for an empty repository.
        check(res)
        return res.json()
    except (httpx.HTTPError, ValueError):
        raise HTTPException(502, "Provider unavailable. Try again shortly.") from None


def has_repository_membership(row):
    permissions = row.get("permissions") or {}
    return (permissions.get("push") is True or permissions.get("admin") is True
            or (row.get("private") is True and permissions.get("pull") is True))


async def verified_repository(full_name, authorization, user):
    if not authorization:
        raise HTTPException(403, "Connect GitHub in Connections to verify repository access.")
    if not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", full_name) or full_name.split("/")[1] in (".", ".."):
        raise HTTPException(422, "Invalid GitHub repository")
    async with client(GH, authorization) as api:
        profile = await read(api, "/user")
        row = await read(api, "/repos/" + full_name)
    if not profile.get("id") or (user.github_user_id and str(profile["id"]) != user.github_user_id):
        raise HTTPException(403, "Use a token from your linked GitHub account.")
    # Public read access alone does not grant access to private webhook activity.
    if (row.get("full_name", "").lower() != full_name.lower() or not isinstance(row.get("id"), int)
            or not has_repository_membership(row)):
        raise HTTPException(403, "GitHub could not confirm repository membership.")
    return row


def pick(row, fields):
    return {key: row.get(key) for key in fields.split()}


async def github_authorization(authorization: str = Header(""), user: User = Depends(get_current_user),
                               db: AsyncSession = Depends(get_db)):
    if authorization:
        return authorization
    saved = await db.get(GithubConnection, user.id)
    if not saved:
        return ""
    try:
        if saved.installation_id:
            expiry = saved.access_expires_at
            if expiry is None or expiry.replace(tzinfo=timezone.utc) <= utcnow() + timedelta(seconds=60):
                saved = await db.get(GithubConnection, user.id, with_for_update=True, populate_existing=True)
                if saved is None:
                    return ""
                expiry = saved.access_expires_at
                if saved.installation_id and (expiry is None or expiry.replace(tzinfo=timezone.utc) <= utcnow() + timedelta(seconds=60)):
                    cipher = connection_cipher()
                    refresh = cipher.decrypt((saved.encrypted_refresh_token or "").encode()).decode()
                    prefix = f"github-refresh:{user.id}:"
                    if not refresh.startswith(prefix):
                        raise InvalidToken()
                    data = await provider_consent.exchange("github", grant_type="refresh_token", refresh_token=refresh[len(prefix):])
                    token = provider_consent.store_github_tokens(saved, data, cipher)
                    await db.commit()
                    return token
        payload = connection_cipher().decrypt(saved.encrypted_token.encode()).decode()
        prefix = f"github:{user.id}:"
        if not payload.startswith(prefix):
            raise InvalidToken()
        return payload[len(prefix):]
    except (InvalidToken, ValueError):
        raise HTTPException(409, "Reconnect GitHub to replace the unreadable token.") from None


@router.get("/repositories")
async def repositories(account: str = Query("", pattern=r"^[a-zA-Z0-9-]{0,39}$"),
                       page: int = Query(1, ge=1), authorization: str = Depends(github_authorization),
                       for_import: bool = False,
                       incoming: str = Header("", alias="Authorization"),
                       user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    saved = await db.get(GithubConnection, user.id) if authorization and not incoming else None
    async with client(GH, authorization) as api:
        if authorization:
            path = "/user/repos"
        else:
            if for_import:
                raise HTTPException(403, "Connect GitHub in Connections to import repositories.")
            if not account and user.github_user_id:
                account = (await read(api, f"/user/{int(user.github_user_id)}"))["login"]
            if not account:
                raise HTTPException(400, "Enter a public GitHub username or connect a token.")
            path = f"/users/{account}/repos"
        if saved and saved.installation_id:
            data = (await read(api, f"/user/installations/{saved.installation_id}/repositories",
                               per_page=100, page=page)).get("repositories", [])
        else:
            data = await read(api, path, sort="updated", per_page=100, page=page)
        items = [pick(r, "id full_name description language default_branch private archived "
                         "stargazers_count forks_count open_issues_count pushed_at updated_at")
                 for r in data if not for_import or has_repository_membership(r)]
        return {"items": items, "more": len(data) == 100} if for_import else items


@router.get("/github/{owner}/{repo}/{kind}")
async def github(owner: str, repo: str, kind: Literal["commits", "runs", "pulls", "issues"],
                 page: int = Query(1, ge=1), authorization: str = Depends(github_authorization)):
    if not re.fullmatch(r"[a-zA-Z0-9-]+/[a-zA-Z0-9_.-]+", f"{owner}/{repo}") or repo in (".", ".."):
        raise HTTPException(400, "Invalid repository")
    async with client(GH, authorization) as api:
        path = "actions/runs" if kind == "runs" else kind
        params = {"state": "all"} if kind in ("pulls", "issues") else {}
        rows = await read(api, f"/repos/{owner}/{repo}/{path}", page=page, per_page=20, **params)
        if kind == "runs":
            rows = rows["workflow_runs"]
        result = []
        for row in rows:
            if kind == "commits":
                commit = row["commit"]
                result.append(dict(title=commit["message"].split("\n")[0], date=commit["author"]["date"],
                                   detail=commit["author"]["name"], status=row["sha"][:7], url=row["html_url"]))
            elif kind == "runs":
                result.append(dict(title=row["display_title"], date=row["created_at"],
                                   detail=f"{row['name']} · {row['head_branch']} · {row['event']}",
                                   status=row["conclusion"] or row["status"], url=row["html_url"]))
            else:
                result.append(dict(title=row["title"], date=row["updated_at"], url=row["html_url"],
                                   detail=f"#{row['number']} · {(row.get('user') or {}).get('login', 'unknown')}",
                                   status="merged" if row.get("merged_at") else row["state"]))
        return result


def connection_cipher():
    try:
        return Fernet(get_settings().vercel_connection_key.strip().encode())
    except ValueError:
        raise HTTPException(503, "Connection storage unavailable. Use a temporary token.") from None


async def vercel_authorization(authorization: str = Header(""), user: User = Depends(get_current_user),
                               db: AsyncSession = Depends(get_db)):
    if authorization:
        return authorization
    saved = await db.get(VercelConnection, user.id)
    if not saved:
        raise HTTPException(400, "Connect Vercel first")
    if saved.installation_id:
        return await provider_consent.vercel_installation_token(saved.installation_id)
    try:
        payload = connection_cipher().decrypt(saved.encrypted_token.encode()).decode()
        owner, bearer = payload.split(":", 1)
        if owner != str(user.id):
            raise InvalidToken()
        return bearer
    except (InvalidToken, ValueError):
        raise HTTPException(409, "Reconnect Vercel to replace the unreadable token.") from None


@router.get("/vercel/connection")
async def connection_status(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    saved = await db.get(VercelConnection, user.id)
    return {"saved": saved is not None, "team": saved.team if saved else ""}


@router.put("/vercel/connection", dependencies=[Depends(require_csrf)])
async def save_connection(team: str = Query("", pattern=r"^[\w-]{0,128}$"),
                          authorization: str = Header(""), user: User = Depends(get_current_user),
                          db: AsyncSession = Depends(get_db)):
    if user.email == "demo@intellideploy.local":
        raise HTTPException(403, "Sign in to a personal account to save credentials.")
    cipher = connection_cipher()
    params = {"teamId" if team.startswith("team_") else "slug": team} if team else {}
    async with client(VC, authorization) as api:
        result = await read(api, "/v10/projects", limit=1, **params)
        if not isinstance(result.get("projects"), list):
            raise HTTPException(502, "Vercel could not verify this workspace.")
    encrypted = cipher.encrypt(f"{user.id}:{authorization}".encode()).decode()
    await db.merge(VercelConnection(user_id=user.id, encrypted_token=encrypted, team=team,
                                     synced_at=utcnow(), last_error=None, credential_expired=False, installation_id=None))
    await db.commit()
    return {"saved": True, "team": team}


@router.delete("/vercel/connection", dependencies=[Depends(require_csrf)])
async def delete_connection(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    saved = await db.get(VercelConnection, user.id)
    if saved:
        await db.delete(saved)
        await db.commit()
    return {"saved": False, "team": ""}


@router.get("/vercel/projects")
async def projects(repo_id: int | None = Query(None, gt=0), team: str = Query("", pattern=r"^[\w-]*$"),
                   authorization: str = Depends(vercel_authorization)):
    params = {"teamId" if team.startswith("team_") else "slug": team} if team else {}
    if repo_id is not None:
        params["repoId"] = str(repo_id)
    found = {}
    cursors = set()
    async with client(VC, authorization) as api:
        while True:
            rows = await read(api, "/v10/projects", limit=100, **params)
            for project in rows["projects"]:
                link = project.get("link") or {}
                github = link.get("type") == "github"
                if repo_id is not None and (not github or str(link.get("repoId")) != str(repo_id)):
                    continue
                item = pick(project, "id name accountId framework")
                if github and link.get("org") and link.get("repo"):
                    item["repository"] = f"{link['org']}/{link['repo']}"
                found[project["id"]] = item
            cursor = (rows.get("pagination") or {}).get("next")
            if cursor is None:
                return list(found.values())
            if str(cursor) in cursors:
                raise HTTPException(502, "Vercel repeated a page. Refresh the project list.")
            cursors.add(str(cursor))
            params["from"] = str(cursor)


@router.get("/vercel/linked/{project_id}")
async def linked_project(project_id: UUID, user: User = Depends(get_current_user),
                         db: AsyncSession = Depends(get_db)):
    project = await get_owned_project(project_id, user=user, db=db)
    saved = await db.get(VercelConnection, user.id)
    if not saved:
        raise HTTPException(400, "Save a Vercel connection in Project Reports to load deployment history.")
    if not project.vercel_project_id:
        raise HTTPException(404, "No Vercel project linked.")
    team = saved.team
    params = {"teamId" if team.startswith("team_") else "slug": team} if team else {}
    async with client(VC, await vercel_authorization("", user, db)) as api:
        data = await read(api, "/v9/projects/" + project.vercel_project_id, **params)
    if data.get("id") != project.vercel_project_id:
        raise HTTPException(404, "Vercel project not found in the connected workspace.")
    return pick(data, "id name accountId framework")


@router.get("/vercel/deployments")
async def deployments(project: str = Query(pattern=IDENT), team: str = Query(pattern=IDENT),
                      until: int | None = None, authorization: str = Depends(vercel_authorization)):
    async with client(VC, authorization) as api:
        rows = await read(api, "/v7/deployments", projectId=project, teamId=team, limit=20,
                          **({"until": until} if until else {}))
        return {"next": rows["pagination"].get("next"), "items": [
            {**pick(d, "uid url state created target ready buildingAt"),
             **pick(d.get("meta") or {}, "githubCommitSha githubCommitRef githubCommitMessage")}
            for d in rows["deployments"]]}


def clean(value, token):
    line = re.sub(r"\x1b\[[0-9;]*m", "", str(value).replace(token, "[redacted]"))
    line = re.sub(r"(?i)(bearer\s+|(?:password|secret|token|api_key)\s*[:=]\s*)\S+", r"\1[redacted]", line)
    return line[:1500]


async def recent_logs(api, project, deployment, team, token):
    """Query the bounded runtime log window used by the Vercel CLI."""
    end = datetime.now(timezone.utc)

    def utc(value):
        return value.isoformat(timespec="milliseconds").replace("+00:00", "Z")

    response = await api.post(
        "/v1/observability/events", params={"teamId": team},
        headers={"x-vercel-observability-query-reason": "intellideploy/runtime"},
        json={
            "event": "vercel.log",
            "scope": {"ownerId": team, "projectIds": [project]},
            "timeRange": {"start": utc(end - timedelta(minutes=15)), "end": utc(end)},
            "select": ["deploymentId", "projectId", "requestMethod", "requestPath", "level", "message"],
            "filter": f'deploymentId:"{deployment}"', "order": "desc", "limit": 100,
        },
    )
    if response.status_code in (400, 403, 404):
        return None  # Some integrations only expose the streaming endpoint.
    check(response)
    rows = response.json()["events"]
    return [clean(" ".join(str(row.get(key) or "") for key in
                           ("timestamp", "level", "requestMethod", "requestPath", "message")), token)
            for row in rows if row.get("deploymentId") == deployment and row.get("projectId") == project]


@router.get("/vercel/logs")
async def logs(kind: Literal["build", "runtime"], project: str = Query(pattern=IDENT),
               deployment: str = Query(pattern=IDENT), team: str = Query(pattern=IDENT),
               offset: int = Query(0, ge=0), authorization: str = Depends(vercel_authorization)):
    async with client(VC, authorization) as api:
        token = authorization[7:]
        if kind == "build":
            rows = await read(api, f"/v3/deployments/{deployment}/events", teamId=team,
                              builds=1, follow=0, limit=-1, direction="forward")
            lines = [clean(f"{r.get('created', '')} {r.get('text', '')}", token)
                     for r in rows[offset:offset+300]]
            return {"lines": lines, "more": len(rows) > offset+300}
        lines = []
        try:
            recent = await recent_logs(api, project, deployment, team, token)
            if recent is not None:
                return {"lines": recent, "more": False, "source": "recent"}
            async with asyncio.timeout(8):
                async with api.stream("GET", f"/v1/projects/{project}/deployments/{deployment}/runtime-logs",
                                      params={"teamId": team}) as stream:
                    check(stream)
                    async for line in stream.aiter_lines():
                        if not line.strip():
                            continue
                        r = json.loads(line)
                        lines.append(clean(" ".join(str(r.get(k) or "") for k in
                                          ("timestamp", "level", "requestMethod", "requestPath",
                                           "responseStatusCode", "message")), token))
                        if len(lines) >= 100:
                            break
        except TimeoutError:
            pass
        except (httpx.HTTPError, ValueError, KeyError):
            raise HTTPException(502, "Cannot read the Vercel runtime stream.") from None
        return {"lines": lines, "more": False, "source": "stream"}
