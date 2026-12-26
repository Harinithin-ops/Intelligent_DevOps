from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy import delete, desc, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db, require_csrf
from app.core.config import get_settings
from app.core.security import (
    CSRF_COOKIE_NAME,
    SESSION_COOKIE_NAME,
    check_rate_limit,
    create_session_token,
    decode_session_token,
    generate_csrf_token,
    hash_password,
    verify_password,
)
from app.models.auth import AuditLog, User, UserSession
from app.models.devops import Alert, InfrastructureMetric
from app.models.projects import Project
from app.schemas.auth import AuditLogOut, Credentials, UserOut

from app.models.access import GithubLinkChallenge

local_demo = APIRouter(prefix="/api/auth")
LINK_COOKIE = "intellideploy_link"

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _client_ip(request: Request) -> str:
    return (request.client.host if request.client else "unknown")[:64]


def _set_auth_cookies(response: Response, token: str, csrf_token: str) -> None:
    cfg = get_settings()
    response.set_cookie(
        SESSION_COOKIE_NAME,
        token,
        httponly=True,
        secure=cfg.effective_cookie_secure,
        samesite="lax",
        max_age=cfg.session_ttl_seconds,
        path="/",
    )
    response.set_cookie(
        CSRF_COOKIE_NAME,
        csrf_token,
        httponly=False,
        secure=cfg.effective_cookie_secure,
        samesite="lax",
        max_age=cfg.session_ttl_seconds,
        path="/",
    )


def _frontend_redirect(error: str | None = None) -> RedirectResponse:
    cfg = get_settings()
    origin = cfg.cors_origin_list[0] if cfg.cors_origin_list else "http://localhost:3000"
    suffix = f"?auth_error={error}" if error else ""
    return RedirectResponse(f"{origin}/{suffix}", status_code=303)


@router.get("/github/status")
async def github_sign_in_status(request: Request):
    cfg = get_settings()
    return {"local_demo": getattr(request.app.state, "local_demo", False),
            "configured": bool(cfg.github_app_client_id and cfg.github_app_client_secret and cfg.github_app_callback_url)}


@router.get("/github")
async def github_sign_in():
    cfg = get_settings()
    if not cfg.github_app_client_id or not cfg.github_app_client_secret or not cfg.github_app_callback_url:
        return _frontend_redirect("github_not_configured")

    state = secrets.token_urlsafe(32)
    redirect = RedirectResponse(
        "https://github.com/login/oauth/authorize?"
        + urlencode({
            "client_id": cfg.github_app_client_id,
            "redirect_uri": cfg.github_app_callback_url,
            "scope": "read:user user:email",
            "state": state,
        }),
        status_code=302,
    )
    redirect.set_cookie(
        "intellideploy_github_oauth_state",
        state,
        httponly=True,
        secure=cfg.effective_cookie_secure,
        samesite="lax",
        max_age=600,
        path="/api/auth/github",
    )
    return redirect


@router.get("/github/callback")
async def github_sign_in_callback(
    request: Request,
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
):
    cfg = get_settings()
    if error:
        return _frontend_redirect("github_cancelled")
    expected_state = request.cookies.get("intellideploy_github_oauth_state", "")
    if not state or not expected_state or not secrets.compare_digest(state, expected_state) or not code:
        return _frontend_redirect("github_state_invalid")
    if not cfg.github_app_client_id or not cfg.github_app_client_secret or not cfg.github_app_callback_url:
        return _frontend_redirect("github_not_configured")

    try:
        async with httpx.AsyncClient(timeout=12.0, follow_redirects=False) as client:
            token_response = await client.post(
                "https://github.com/login/oauth/access_token",
                headers={"Accept": "application/json"},
                data={
                    "client_id": cfg.github_app_client_id,
                    "client_secret": cfg.github_app_client_secret,
                    "code": code,
                    "redirect_uri": cfg.github_app_callback_url,
                    "state": state,
                },
            )
            token_response.raise_for_status()
            access_token = token_response.json().get("access_token")
            if not access_token:
                return _frontend_redirect("github_token_failed")
            headers = {"Authorization": f"Bearer {access_token}", "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
            profile_response = await client.get("https://api.github.com/user", headers=headers)
            profile_response.raise_for_status()
            profile = profile_response.json()
            emails_response = await client.get("https://api.github.com/user/emails", headers=headers)
            emails_response.raise_for_status()
            verified = [row for row in emails_response.json() if row.get("verified") and row.get("primary")]
            email = verified[0].get("email") if verified else None
    except (httpx.HTTPError, ValueError, TypeError):
        return _frontend_redirect("github_exchange_failed")

    github_id = str(profile.get("id", ""))
    if not github_id or not email:
        return _frontend_redirect("github_email_unavailable")

    user = (await db.execute(select(User).where(User.github_user_id == github_id))).scalar_one_or_none()
    if user is None:
        user = (await db.execute(select(User).where(func.lower(User.email) == str(email).lower()))).scalar_one_or_none()
        if user is not None and user.github_user_id not in (None, github_id):
            return _frontend_redirect("github_account_conflict")
        if user is not None:
            if not user.is_active:
                return _frontend_redirect("github_account_disabled")
            secret = secrets.token_urlsafe(32)
            now = datetime.now(timezone.utc)
            await db.execute(delete(GithubLinkChallenge).where(GithubLinkChallenge.expires_at <= now))
            db.add(GithubLinkChallenge(digest=hashlib.sha256(secret.encode()).hexdigest(),
                   user_id=user.id, github_id=github_id, expires_at=now + timedelta(minutes=5)))
            await db.commit()
            redirect = _frontend_redirect("github_password_required")
            redirect.delete_cookie("intellideploy_github_oauth_state", path="/api/auth/github")
            redirect.set_cookie(LINK_COOKIE, secret, httponly=True, secure=cfg.effective_cookie_secure,
                                samesite="strict", path="/api/auth/login", max_age=300)
            return redirect
        user = User(email=str(email).lower(), password_hash=hash_password(secrets.token_urlsafe(48)))
        db.add(user)
        await db.flush()
        user.github_user_id = github_id

    if not user.is_active:
        return _frontend_redirect("github_account_disabled")

    token, jti, expires_at = create_session_token(str(user.id), settings=cfg)
    db.add(UserSession(jti=jti, user_id=user.id, expires_at=expires_at))
    db.add(AuditLog(user_id=user.id, action="auth.github_login", resource_type="user", resource_id=str(user.id), detail="Signed in with GitHub", ip_address=_client_ip(request)))
    await db.commit()

    csrf_token = generate_csrf_token()
    redirect = _frontend_redirect()
    redirect.delete_cookie("intellideploy_github_oauth_state", path="/api/auth/github")
    _set_auth_cookies(redirect, token, csrf_token)
    return redirect


@router.post("/register", status_code=201, response_model=UserOut)
async def register(data: Credentials, request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    cfg = get_settings()
    ip = _client_ip(request)
    allowed, retry_after = await check_rate_limit(db,
        f"register:{ip}", cfg.auth_rate_limit_max_attempts, cfg.auth_rate_limit_window_seconds
    )
    if not allowed:
        raise HTTPException(status_code=429, detail=f"Too many registration attempts. Retry in {retry_after}s.")

    existing = (await db.execute(select(User).where(User.email == data.email))).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status_code=409, detail="Email is already registered")

    user = User(email=data.email, password_hash=hash_password(data.password))
    db.add(user)
    await db.flush()

    token, jti, expires_at = create_session_token(str(user.id), settings=cfg)
    db.add(UserSession(jti=jti, user_id=user.id, expires_at=expires_at))
    db.add(
        AuditLog(
            user_id=user.id,
            action="auth.register",
            resource_type="user",
            resource_id=str(user.id),
            detail="Account created",
            ip_address=ip,
        )
    )
    await db.commit()

    csrf_token = generate_csrf_token()
    _set_auth_cookies(response, token, csrf_token)
    return UserOut(id=str(user.id), email=user.email, role=user.role, csrf_token=csrf_token, github_connected=bool(user.github_user_id))


@router.post("/login", response_model=UserOut)
async def login(data: Credentials, request: Request, response: Response, confirm_github: bool = False, db: AsyncSession = Depends(get_db)):
    cfg = get_settings()
    ip = _client_ip(request)
    allowed, retry_after = await check_rate_limit(db,
        f"login:{ip}", cfg.auth_rate_limit_max_attempts, cfg.auth_rate_limit_window_seconds
    )
    if not allowed:
        raise HTTPException(status_code=429, detail=f"Too many login attempts. Retry in {retry_after}s.")

    user = (await db.execute(select(User).where(User.email == data.email))).scalar_one_or_none()
    now = datetime.now(timezone.utc)

    if user and user.locked_until:
        locked_until = user.locked_until if user.locked_until.tzinfo else user.locked_until.replace(tzinfo=timezone.utc)
        if locked_until > now:
            wait = max(1, int((locked_until - now).total_seconds()))
            raise HTTPException(status_code=429, detail=f"Account temporarily locked. Retry in {wait}s.")

    valid = bool(user and user.is_active and verify_password(data.password, user.password_hash))
    if not valid:
        if user is not None:
            user.failed_login_attempts += 1
            if user.failed_login_attempts >= cfg.auth_rate_limit_max_attempts:
                user.locked_until = now + timedelta(seconds=cfg.auth_lockout_seconds)
            db.add(
                AuditLog(
                    user_id=user.id,
                    action="auth.login_failed",
                    resource_type="user",
                    resource_id=str(user.id),
                    detail="Failed login attempt",
                    ip_address=ip,
                )
            )
            await db.commit()
        raise HTTPException(status_code=401, detail="Invalid email or password")

    assert user is not None
    secret = request.cookies.get(LINK_COOKIE)
    if confirm_github:
        if not secret:
            raise HTTPException(409, "Link expired. Continue with GitHub again.")
        digest = hashlib.sha256(secret.encode()).hexdigest()
        github_id = await db.scalar(delete(GithubLinkChallenge).where(
            GithubLinkChallenge.digest == digest, GithubLinkChallenge.user_id == user.id,
            GithubLinkChallenge.expires_at > now,
        ).returning(GithubLinkChallenge.github_id))
        if not github_id:
            raise HTTPException(409, "Link expired or email does not match. Continue with GitHub again.")
        linked = await db.scalar(update(User).where(User.id == user.id, User.github_user_id.is_(None))
                                 .values(github_user_id=github_id).returning(User.id))
        if not linked:
            raise HTTPException(409, "This account already has a GitHub connection.")
        db.add(AuditLog(user_id=user.id, action="auth.github_link", resource_type="user",
                        resource_id=str(user.id), ip_address=ip))
        response.delete_cookie(LINK_COOKIE, path="/api/auth/login")
    user.failed_login_attempts = 0
    user.locked_until = None

    token, jti, expires_at = create_session_token(str(user.id), settings=cfg)
    db.add(UserSession(jti=jti, user_id=user.id, expires_at=expires_at))
    db.add(
        AuditLog(
            user_id=user.id,
            action="auth.login",
            resource_type="user",
            resource_id=str(user.id),
            detail="Signed in",
            ip_address=ip,
        )
    )
    await db.commit()

    csrf_token = generate_csrf_token()
    _set_auth_cookies(response, token, csrf_token)
    return UserOut(id=str(user.id), email=user.email, role=user.role, csrf_token=csrf_token, github_connected=bool(user.github_user_id))


@local_demo.post("/demo", response_model=UserOut)
async def demo_login(request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    cfg = get_settings()
    if cfg.app_env != "development":
        raise HTTPException(status_code=404, detail="Demo access is available only in development mode")

    origin = request.headers.get("origin", "").rstrip("/")
    if origin not in cfg.cors_origin_list:
        raise HTTPException(status_code=403, detail="Demo access must come from the configured local dashboard")

    ip = _client_ip(request)
    allowed, retry_after = await check_rate_limit(db,
        f"demo:{ip}", cfg.auth_rate_limit_max_attempts, cfg.auth_rate_limit_window_seconds
    )
    if not allowed:
        raise HTTPException(status_code=429, detail=f"Too many demo sign-ins. Retry in {retry_after}s.")

    email = "demo@intellideploy.local"
    user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if user is None:
        user = User(email=email, password_hash=hash_password(secrets.token_urlsafe(32)), role="operator")
        db.add(user)
        await db.flush()
    elif not user.is_active:
        raise HTTPException(status_code=403, detail="The local demo account is disabled")

    projects = (
        await db.execute(
            select(Project).where(Project.owner_id == user.id).order_by(Project.created_at.desc())
        )
    ).scalars().all()
    project = next((item for item in projects if item.health_url), None)
    if project is None:
        project = Project(
            owner_id=user.id,
            name="Hotel Ordering Demo",
            description="Local demo project. Host resource values are sample telemetry; HTTP probes are live.",
            health_url="https://kavithahotel.vercel.app/",
            environment="staging",
        )
        db.add(project)
        await db.flush()

    has_demo_metrics = (
        await db.execute(
            select(InfrastructureMetric.id)
            .where(InfrastructureMetric.project_id == project.id, InfrastructureMetric.source == "demo-sample")
            .limit(1)
        )
    ).scalar_one_or_none()
    if has_demo_metrics is None:
        now = datetime.now(timezone.utc)
        samples = [
            (24.0, 51.0, 38.0, 128.0, 172.0),
            (29.0, 53.0, 39.0, 146.0, 181.0),
            (33.0, 55.0, 39.0, 159.0, 168.0),
            (31.0, 54.0, 40.0, 171.0, 194.0),
            (38.0, 57.0, 40.0, 184.0, 207.0),
            (35.0, 58.0, 41.0, 193.0, 202.0),
            (42.0, 59.0, 41.0, 208.0, 219.0),
            (39.0, 61.0, 42.0, 221.0, 231.0),
            (46.0, 62.0, 42.0, 233.0, 244.0),
            (91.0, 64.0, 43.0, 249.0, 318.0),
            (48.0, 63.0, 43.0, 236.0, 226.0),
            (37.0, 60.0, 42.0, 214.0, 188.0),
        ]
        for index, (cpu, memory, disk, network, latency) in enumerate(samples):
            db.add(
                InfrastructureMetric(
                    project_id=project.id,
                    source="demo-sample",
                    cpu_percent=cpu,
                    memory_percent=memory,
                    disk_percent=disk,
                    network_kbps=network,
                    response_time_ms=latency,
                    error_rate=0.0,
                    restart_count=0,
                    http_status=200,
                    recorded_at=now - timedelta(minutes=len(samples) - index - 1),
                )
            )
        db.add(
            Alert(
                project_id=project.id,
                metric_name="cpu_percent",
                threshold=85.0,
                observed_value=91.0,
                severity="warning",
                status="open",
                message="Demo sample: CPU threshold reached (91%). Resolve this example alert to exercise alert handling.",
            )
        )

    token, jti, expires_at = create_session_token(str(user.id), settings=cfg)
    db.add(UserSession(jti=jti, user_id=user.id, expires_at=expires_at))
    db.add(
        AuditLog(
            user_id=user.id,
            action="auth.demo_login",
            resource_type="user",
            resource_id=str(user.id),
            detail="Local demo workspace opened",
            ip_address=ip,
        )
    )
    await db.commit()

    csrf_token = generate_csrf_token()
    _set_auth_cookies(response, token, csrf_token)
    return UserOut(id=str(user.id), email=user.email, role=user.role, csrf_token=csrf_token, github_connected=bool(user.github_user_id))


@router.post("/logout", status_code=204, dependencies=[Depends(require_csrf)])
async def logout(request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    token = request.cookies.get(SESSION_COOKIE_NAME, "")
    claims = decode_session_token(token)
    if claims and claims.get("jti"):
        session_row = (
            await db.execute(select(UserSession).where(UserSession.jti == str(claims["jti"])))
        ).scalar_one_or_none()
        if session_row is not None and session_row.revoked_at is None:
            session_row.revoked_at = datetime.now(timezone.utc)
            db.add(
                AuditLog(
                    user_id=session_row.user_id,
                    action="auth.logout",
                    resource_type="session",
                    resource_id=str(session_row.id),
                    detail="Session revoked",
                    ip_address=_client_ip(request),
                )
            )
            await db.commit()

    response.delete_cookie(SESSION_COOKIE_NAME, path="/")
    response.delete_cookie(CSRF_COOKIE_NAME, path="/")


@router.get("/me", response_model=UserOut)
async def me(request: Request, response: Response, user: User = Depends(get_current_user)):
    cfg = get_settings()
    csrf_token = request.cookies.get(CSRF_COOKIE_NAME) or generate_csrf_token()
    if not request.cookies.get(CSRF_COOKIE_NAME):
        response.set_cookie(
            CSRF_COOKIE_NAME,
            csrf_token,
            httponly=False,
            secure=cfg.effective_cookie_secure,
            samesite="lax",
            max_age=cfg.session_ttl_seconds,
            path="/",
        )
    return UserOut(
        id=str(user.id),
        email=user.email,
        role=user.role,
        csrf_token=csrf_token,
        github_connected=bool(user.github_user_id),
    )


@router.get("/audit-logs", response_model=list[AuditLogOut])
async def list_audit_logs(
    limit: int = 25,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    safe_limit = max(1, min(limit, 100))
    rows = (
        await db.execute(
            select(AuditLog)
            .where(AuditLog.user_id == user.id)
            .order_by(desc(AuditLog.created_at))
            .limit(safe_limit)
        )
    ).scalars().all()
    return [
        AuditLogOut(
            id=str(row.id),
            action=row.action,
            resource_type=row.resource_type,
            resource_id=row.resource_id,
            detail=row.detail,
            created_at=row.created_at,
        )
        for row in rows
    ]
