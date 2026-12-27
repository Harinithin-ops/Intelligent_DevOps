"""Normalize provider records into a project delivery timeline."""
import asyncio
import time
from datetime import datetime, timezone
from urllib.parse import urlsplit

from fastapi import HTTPException
from sqlalchemy import select

from app.models.devops import DeliveryEvent
from app.services.website_monitor import fetch_public


def timestamp(value):
    if isinstance(value, (float, int)):
        return datetime.fromtimestamp(value / 1000, timezone.utc)
    if isinstance(value, str):
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    return datetime.now(timezone.utc)


def run_status(status, conclusion=None):
    if conclusion:
        return {"success": "succeeded", "failure": "failed", "timed_out": "failed",
                "action_required": "failed", "cancelled": "cancelled"}.get(conclusion, conclusion)
    return {"in_progress": "running", "queued": "queued", "waiting": "queued",
            "pending": "queued", "requested": "queued"}.get(status, status or "unknown")


def safe_link(value, domain):
    if not isinstance(value, str):
        return None
    parsed = urlsplit(value)
    if parsed.scheme != "https" or parsed.username or not parsed.hostname:
        return None
    if parsed.hostname != domain and not parsed.hostname.endswith("." + domain):
        return None
    return value[:500]


async def put(db, project_id, key, stage, status, title, occurred, sha=None, deployment=None,
              url=None, duration=None, repository_id=None):
    event = await db.scalar(select(DeliveryEvent).where(
        DeliveryEvent.project_id == project_id, DeliveryEvent.event_key == key
    ))
    if not event:
        event = DeliveryEvent(project_id=project_id, event_key=key)
        db.add(event)
    event.stage, event.status, event.title = stage, status, title[:250]
    event.occurred_at, event.commit_sha = occurred, sha
    event.deployment_id, event.url, event.duration_seconds = deployment, url, duration
    event.repository_id = repository_id
    await db.flush()


async def put_run(db, project_id, run, repository_id):
    existing = await db.scalar(select(DeliveryEvent).where(
        DeliveryEvent.project_id == project_id, DeliveryEvent.event_key == "github-run:" + str(run["id"])))
    state = run_status(run.get("status"), run.get("conclusion"))
    if existing and existing.status in {"succeeded", "failed", "cancelled"} and state in {"queued", "running"}:
        return
    start = timestamp(run.get("run_started_at") or run.get("created_at"))
    end = timestamp(run["updated_at"]) if run.get("status") == "completed" and run.get("updated_at") else None
    duration = max(0, (end - start).total_seconds()) if end else None
    await put(db, project_id, "github-run:" + str(run["id"]), "actions",
              state, run.get("name") or "GitHub Actions",
              start, sha=run.get("head_sha"), url=safe_link(run.get("html_url"), "github.com"),
              duration=duration, repository_id=repository_id)


async def sync_project(db, project, user):
    from app.api import reports
    from app.models.auth import VercelConnection
    from app.models.projects import Repository

    errors = []
    repos = (await db.scalars(select(Repository).where(
        Repository.project_id == project.id, Repository.access_expires_at > datetime.now(timezone.utc)
    ))).all()
    token = ""
    if repos:
        try:
            token = await reports.github_authorization("", user, db)
        except HTTPException:
            errors.append("GitHub could not be synchronized. Check the saved connection and repository access.")
            repos = []
    for repo in repos:
        try:
            await reports.verified_repository(repo.full_name, token, user)
            async with reports.client(reports.GH, token) as api:
                commits = await reports.read(api, f"/repos/{repo.full_name}/commits", per_page=20)
                runs = await reports.read(api, f"/repos/{repo.full_name}/actions/runs", per_page=20)
            for commit in commits:
                data = commit["commit"]
                await put(db, project.id, "commit:" + commit["sha"], "commit", "recorded",
                          data["message"].splitlines()[0] if data["message"] else "Commit",
                          timestamp(data["author"]["date"]), sha=commit["sha"],
                          url=safe_link(commit.get("html_url"), "github.com"), repository_id=repo.id)
            for run in runs.get("workflow_runs", []):
                await put_run(db, project.id, run, repo.id)
        except (HTTPException, KeyError, ValueError, TypeError):
            errors.append("GitHub could not be synchronized. Check the saved connection and repository access.")
    if project.vercel_project_id:
        try:
            saved = await db.get(VercelConnection, user.id)
            if not saved:
                raise HTTPException(400, "Connect Vercel")
            token = await reports.vercel_authorization("", user, db)
            params = {"teamId" if saved.team.startswith("team_") else "slug": saved.team} if saved.team else {}
            async with reports.client(reports.VC, token) as api:
                result = await reports.read(api, "/v7/deployments", projectId=project.vercel_project_id,
                                            limit=20, **params)
            for dep in result.get("deployments", []):
                identity = dep["uid"]
                status = {"READY": "succeeded", "ERROR": "failed", "CANCELED": "cancelled",
                          "BUILDING": "running", "QUEUED": "queued", "INITIALIZING": "queued"}.get(
                              dep.get("state"), "unknown")
                sha = (dep.get("meta") or {}).get("githubCommitSha")
                url = safe_link("https://" + dep["url"], "vercel.app") if dep.get("url") else None
                created = timestamp(dep.get("created"))
                duration = None
                if dep.get("buildingAt") and dep.get("ready"):
                    duration = max(0, (dep["ready"] - dep["buildingAt"]) / 1000)
                await put(db, project.id, "vercel:" + identity, "deployment", status,
                          "Vercel deployment " + identity, created, sha=sha, deployment=identity,
                          url=safe_link(dep.get("inspectorUrl"), "vercel.com") or url, duration=duration)
                exists = await db.scalar(select(DeliveryEvent.id).where(
                    DeliveryEvent.project_id == project.id, DeliveryEvent.event_key == "health:" + identity))
                if status == "succeeded" and url and not exists:
                    start = time.perf_counter()
                    try:
                        code, _ = await asyncio.wait_for(fetch_public(url), timeout=12)
                        healthy = 200 <= code < 300
                    except (OSError, ValueError, TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
                        healthy = False
                    await put(db, project.id, "health:" + identity, "health", "succeeded" if healthy else "failed",
                              "Deployment URL health check", datetime.now(timezone.utc), sha=sha,
                              deployment=identity, url=url, duration=round(time.perf_counter() - start, 3))
        except (HTTPException, KeyError, ValueError, TypeError):
            errors.append("Vercel could not be synchronized. Check the saved connection and project access.")
    project.delivery_synced_at = datetime.now(timezone.utc)
    await db.commit()
    return errors
