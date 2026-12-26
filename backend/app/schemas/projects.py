from datetime import datetime
from pydantic import BaseModel, Field


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    health_url: str | None = Field(default=None, max_length=500)
    environment: str = Field(default="staging", pattern=r"^[a-z0-9_-]{2,40}$")


class ProjectUpdate(BaseModel):
    docker_image: str | None = Field(None, max_length=350, pattern=r"^[A-Za-z0-9_./:@-]*$")
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    health_url: str | None = Field(default=None, max_length=500)
    environment: str | None = Field(default=None, pattern=r"^[a-z0-9_-]{2,40}$")


class RepositoryInput(BaseModel):
    full_name: str = Field(min_length=3, max_length=250)
    html_url: str = Field(min_length=10, max_length=500)
    default_branch: str = Field(default="main", min_length=1, max_length=100)


class RepositoryOut(BaseModel):
    id: str
    project_id: str
    verified: bool
    provider: str
    full_name: str
    html_url: str
    default_branch: str
    created_at: datetime


class ProjectOut(BaseModel):
    docker_image: str | None = None
    id: str
    vercel_project_id: str | None = None
    vercel_repository: str | None = None
    name: str
    description: str | None
    health_url: str | None
    environment: str
    created_at: datetime
    updated_at: datetime | None = None
    repositories: list[RepositoryOut]


class PaginatedProjects(BaseModel):
    items: list[ProjectOut]
    total: int
    limit: int
    offset: int
