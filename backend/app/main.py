from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

import app.core.database as db_module
from app.api import ai, auth, connections, dashboard, delivery, docker, health, monitoring, operations, pipelines, project_imports, projects, provider_consent, reports, webhooks
from app.core.config import PLACEHOLDER_SECRETS, get_settings

logger = logging.getLogger("intellideploy")


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings = get_settings()
    if settings.session_secret in PLACEHOLDER_SECRETS:
        logger.warning("Using a placeholder SESSION_SECRET in %s mode. Configure a unique secret in .env.", settings.app_env)
    if settings.auto_run_migrations:
        await db_module.run_migrations()
    yield
    await db_module.engine.dispose()


def create_app() -> FastAPI:
    settings = get_settings()
    settings.validate_startup()
    application = FastAPI(title="IntelliDeploy API", version="0.4.0", lifespan=lifespan)

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
        allow_headers=[
            "Content-Type",
            "Authorization",
            "X-CSRF-Token",
            "X-GitHub-Authorization",
            "X-GitHub-Event",
            "X-Hub-Signature-256",
            "X-GitHub-Delivery",
        ],
    )

    @application.exception_handler(Exception)
    async def unhandled_exception_handler(_: Request, exc: Exception):
        logger.error("Unhandled API exception (%s)", type(exc).__name__)
        return JSONResponse(status_code=500, content={"detail": "An internal server error occurred"})

    application.include_router(health.router)
    application.include_router(connections.router)
    application.include_router(provider_consent.router)
    application.include_router(delivery.router)
    application.include_router(docker.router)
    application.include_router(reports.router)
    application.include_router(project_imports.router)
    application.include_router(auth.router)
    application.include_router(projects.router)
    application.include_router(webhooks.router)
    application.include_router(dashboard.router)
    application.include_router(pipelines.router)
    application.include_router(monitoring.router)
    application.include_router(ai.router)
    application.include_router(operations.router)
    return application


app = create_app()
