import hashlib
import hmac
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from uuid import uuid4

from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, HttpUrl
from sqlalchemy import DateTime, String, select, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

load_dotenv()
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql+asyncpg://intellideploy:local_dev_only_change_me@localhost:5432/intellideploy")
engine = create_async_engine(DATABASE_URL, pool_pre_ping=True)
Session = async_sessionmaker(engine, expire_on_commit=False)

class Base(DeclarativeBase):
    pass

class Project(Base):
    __tablename__ = "projects"
    id: Mapped[object] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

class Repository(Base):
    __tablename__ = "repositories"
    id: Mapped[object] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    project_id: Mapped[object] = mapped_column(UUID(as_uuid=True), index=True)
    provider: Mapped[str] = mapped_column(String(30), default="github")
    full_name: Mapped[str] = mapped_column(String(250), unique=True)
    html_url: Mapped[str] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

@asynccontextmanager
async def lifespan(_: FastAPI):
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    yield
    await engine.dispose()

app = FastAPI(title="IntelliDeploy API", version="0.2.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=os.getenv("CORS_ORIGINS", "http://localhost:3000").split(","), allow_credentials=True, allow_methods=["GET", "POST"], allow_headers=["Authorization", "Content-Type", "X-GitHub-Event", "X-Hub-Signature-256", "X-GitHub-Delivery"])

class ProjectInput(BaseModel):
    name: str
    description: str | None = None

class RepositoryInput(BaseModel):
    full_name: str
    html_url: HttpUrl

@app.get("/api/health")
async def health():
    try:
        async with engine.connect() as db: await db.execute(text("SELECT 1"))
        return {"status": "ok", "service": "intellideploy-api", "database": "ok"}
    except Exception:
        return {"status": "degraded", "service": "intellideploy-api", "database": "unavailable"}

@app.get("/api/projects")
async def list_projects():
    async with Session() as db:
        rows = (await db.execute(select(Project).order_by(Project.created_at.desc()))).scalars().all()
        return [{"id": str(p.id), "name": p.name, "description": p.description, "created_at": p.created_at} for p in rows]

@app.post("/api/projects", status_code=201)
async def create_project(payload: ProjectInput):
    name = payload.name.strip()
    if not name: raise HTTPException(422, "Project name cannot be empty")
    async with Session() as db:
        if (await db.execute(select(Project).where(Project.name == name))).scalar_one_or_none():
            raise HTTPException(409, "A project with this name already exists")
        project = Project(name=name, description=payload.description)
        db.add(project)
        await db.commit()
        await db.refresh(project)
        return {"id": str(project.id), "name": project.name, "description": project.description, "created_at": project.created_at}

@app.post("/api/projects/{project_id}/repositories", status_code=201)
async def add_repository(project_id: str, payload: RepositoryInput):
    async with Session() as db:
        project = await db.get(Project, project_id)
        if project is None: raise HTTPException(404, "Project not found")
        repo = Repository(project_id=project.id, full_name=payload.full_name.strip(), html_url=str(payload.html_url))
        db.add(repo)
        try: await db.commit()
        except Exception:
            await db.rollback()
            raise HTTPException(409, "Repository is already registered")
        return {"id": str(repo.id), "project_id": str(repo.project_id), "provider": repo.provider, "full_name": repo.full_name, "html_url": repo.html_url}

@app.post("/api/webhooks/github")
async def github_webhook(payload: dict, x_hub_signature_256: str = Header(default=""), x_github_event: str = Header(default=""), x_github_delivery: str = Header(default="")):
    secret = os.getenv("GITHUB_WEBHOOK_SECRET", "")
    if not secret: raise HTTPException(503, "GitHub webhook secret is not configured")
    import json
    body = json.dumps(payload, separators=(",", ":")).encode()
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, x_hub_signature_256): raise HTTPException(401, "Invalid webhook signature")
    return {"accepted": True, "event": x_github_event, "delivery": x_github_delivery, "action": payload.get("action")}

@app.get("/api/dashboard/overview")
async def dashboard_overview():
    async with Session() as db:
        count = len((await db.execute(select(Project.id))).all())
    return {"environment":"local development","services":{"api":"ok","database":"ok","monitoring":"not_configured"},"metrics":{"projects":count,"running_applications":0,"successful_deployments":0,"failed_deployments":0,"active_incidents":0,"security_vulnerabilities":0,"failure_predictions":0},"series":{"cpu":[],"memory":[],"network":[],"deployments":[],"response_time":[]},"recent_activity":[]}
