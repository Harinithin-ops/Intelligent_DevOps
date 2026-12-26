from __future__ import annotations

import hashlib
import hmac
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.devops import Deployment, Pipeline, PipelineRun
from app.models.projects import Repository, WebhookEvent


def verify_github_signature(secret: str, raw_body: bytes, signature_header: str) -> bool:
    if not secret or not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header)


def _strip_ref_prefix(ref: str | None) -> str | None:
    if not ref:
        return None
    if ref.startswith("refs/heads/"):
        return ref[len("refs/heads/") :]
    if ref.startswith("refs/tags/"):
        return ref[len("refs/tags/") :]
    return ref


def extract_webhook_metadata(event_type: str, payload: dict[str, Any]) -> dict[str, Any]:
    repo_raw = (payload.get("repository") or {}).get("full_name")
    repo_norm = repo_raw.strip().lower() if isinstance(repo_raw, str) and repo_raw.strip() else None
    sender = (payload.get("sender") or {}).get("login")
    action = payload.get("action") if isinstance(payload.get("action"), str) else None
    branch: str | None = None
    commit_sha: str | None = None
    summary: str
    status = "processed"

    if event_type == "ping":
        hook_id = payload.get("hook_id")
        zen = payload.get("zen") or "Webhook handshake succeeded"
        summary = f"GitHub ping verified (hook {hook_id}): {zen}"[:500]
    elif event_type == "push":
        branch = _strip_ref_prefix(payload.get("ref"))
        commit_sha = payload.get("after")
        commits = payload.get("commits") or []
        head_msg = ((payload.get("head_commit") or {}).get("message") or "").splitlines()[0]
        pusher = (payload.get("pusher") or {}).get("name") or sender or "developer"
        sender = pusher
        count = len(commits) if isinstance(commits, list) else 0
        detail = f" — {head_msg}" if head_msg else ""
        summary = f"Pushed {count} commit(s) to {branch or 'branch'}{detail}"[:500]
    elif event_type == "pull_request":
        pr = payload.get("pull_request") or {}
        number = payload.get("number") or pr.get("number")
        title = pr.get("title") or "Pull request"
        branch = (pr.get("head") or {}).get("ref")
        commit_sha = (pr.get("head") or {}).get("sha")
        merged = bool(pr.get("merged"))
        verb = "merged" if action == "closed" and merged else (action or "updated")
        summary = f"PR #{number} {verb}: {title}"[:500]
    elif event_type == "workflow_run":
        run = payload.get("workflow_run") or {}
        wf_name = run.get("name") or "Workflow"
        branch = run.get("head_branch")
        commit_sha = run.get("head_sha")
        run_status = run.get("conclusion") or run.get("status") or action or "updated"
        summary = f"Workflow '{wf_name}' {run_status} on {branch or 'default branch'}"[:500]
    elif event_type == "deployment":
        dep = payload.get("deployment") or {}
        env_name = dep.get("environment") or "environment"
        branch = dep.get("ref")
        commit_sha = dep.get("sha")
        summary = f"Deployment requested for {env_name} ({branch or 'ref'})"[:500]
    elif event_type == "deployment_status":
        ds = payload.get("deployment_status") or {}
        dep = payload.get("deployment") or {}
        state = ds.get("state") or "updated"
        env_name = ds.get("environment") or dep.get("environment") or "environment"
        branch = dep.get("ref")
        commit_sha = dep.get("sha")
        summary = f"Deployment to {env_name}: {state}"[:500]
    elif event_type == "issues":
        issue = payload.get("issue") or {}
        summary = f"Issue #{issue.get('number', '?')} {action or 'updated'}: {issue.get('title', '')}"[:500]
    else:
        status = "ignored"
        summary = f"Received GitHub '{event_type}' event"[:500]

    return {
        "repository": repo_norm,
        "action": action,
        "actor": sender,
        "branch": branch,
        "commit_sha": commit_sha[:64] if isinstance(commit_sha, str) else None,
        "summary": summary,
        "status": status,
    }


async def _sync_pipeline_or_deployment(db: AsyncSession, event: WebhookEvent, repo: Repository) -> None:
    payload = event.payload or {}
    if event.event_type == "workflow_run":
        run_data = payload.get("workflow_run") or {}
        wf_name = str(run_data.get("name") or "GitHub Actions CI")[:120]
        branch = str(run_data.get("head_branch") or repo.default_branch or "main")[:100]
        run_id = run_data.get("id")
        if not isinstance(run_id, int):
            return
        await db.refresh(repo, with_for_update=True)
        url = f"https://github.com/{repo.full_name}/actions/runs/{run_id}"
        run = await db.scalar(select(PipelineRun).where(
            PipelineRun.project_id == repo.project_id, PipelineRun.github_url == url
        ))
        path = str(run_data.get("path") or ".github/workflows/ci-cd.yml")[:200]
        pipeline = await db.get(Pipeline, run.pipeline_id) if run else await db.scalar(
            select(Pipeline).where(Pipeline.repository_id == repo.id,
                                   Pipeline.workflow_file == path, Pipeline.branch == branch).limit(1)
        )
        if not pipeline:
            pipeline = Pipeline(webhook_repo_id=repo.github_repo_id, project_id=repo.project_id, repository_id=repo.id,
                                name=wf_name, workflow_file=path, branch=branch, status="idle")
            db.add(pipeline)
            await db.flush()
        conclusion = run_data.get("conclusion")
        status = "running" if run_data.get("status") == "in_progress" else "queued"
        if conclusion:
            status = {"failure": "failed", "timed_out": "failed"}.get(conclusion, conclusion)
        if run is None:
            run = PipelineRun(pipeline_id=pipeline.id, project_id=repo.project_id,
                              branch=branch, github_url=url, trigger_source="github_webhook")
            db.add(run)
        elif run.finished_at or (run.status == "running" and status == "queued"):
            return
        run.webhook_repo_id = repo.github_repo_id
        run.status = status
        run.commit_sha = event.commit_sha
        run.logs = f"GitHub Actions run {run_id}: {conclusion or status}"
        if conclusion:
            run.finished_at = datetime.now(timezone.utc)
        await db.flush()
        latest = await db.scalar(select(PipelineRun.id).where(
            PipelineRun.pipeline_id == pipeline.id
        ).order_by(PipelineRun.started_at.desc()).limit(1))
        if latest == run.id:
            pipeline.status = status
    elif event.event_type == "deployment_status":
        ds = payload.get("deployment_status") or {}
        dep = payload.get("deployment") or {}
        state = str(ds.get("state") or "pending")
        mapped_status = "succeeded" if state == "success" else ("failed" if state in {"failure", "error"} else "in_progress")
        health_status = "unknown"
        db.add(
            Deployment(
                webhook_repo_id=repo.github_repo_id,
                project_id=repo.project_id,
                version=(event.commit_sha or "latest")[:12],
                commit_sha=event.commit_sha,
                strategy="github-deployment",
                traffic_percent=100,
                status=mapped_status,
                health_status=health_status,
                deployed_by=event.actor or (dep.get("creator") or {}).get("login"),
            )
        )


async def process_webhook_event(db: AsyncSession, event: WebhookEvent) -> WebhookEvent:
    """Process a stored WebhookEvent idempotently into activity and pipeline/deployment records."""
    try:
        meta = extract_webhook_metadata(event.event_type, event.payload or {})
        event.repository = meta["repository"] or event.repository
        event.action = meta["action"]
        event.actor = meta["actor"]
        event.branch = meta["branch"]
        event.commit_sha = meta["commit_sha"]
        event.summary = meta["summary"]
        event.error_message = None

        remote_id = (event.payload.get("repository") or {}).get("id")
        if event.repository and isinstance(remote_id, int):
            repos = (await db.scalars(select(Repository).where(
                Repository.access_expires_at > func.now(),
                Repository.github_repo_id == str(remote_id),
                func.lower(Repository.full_name) == event.repository.lower()
            ).order_by(Repository.created_at, Repository.id))).all()
            if repos:
                event.repository_id = repos[0].id
                event.project_id = repos[0].project_id
                for repo in repos:
                    if repo == repos[0] or event.event_type == "workflow_run":
                        await _sync_pipeline_or_deployment(db, event, repo)
                    if event.event_type == "workflow_run" and (event.payload or {}).get("workflow_run", {}).get("id"):
                        from app.models.projects import Project
                        from app.services.delivery_timeline import put_run
                        await db.scalar(select(Project.id).where(Project.id == repo.project_id).with_for_update())
                        await put_run(db, repo.project_id, event.payload["workflow_run"], repo.id)

        event.status = meta["status"]
        event.processed_at = datetime.now(timezone.utc)
    except Exception as exc:
        event.status = "failed"
        event.error_message = f"Processing failed: {type(exc).__name__}"[:500]
        event.processed_at = datetime.now(timezone.utc)

    return event
