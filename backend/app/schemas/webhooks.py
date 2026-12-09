from datetime import datetime
from pydantic import BaseModel


class WebhookEventOut(BaseModel):
    id: str
    delivery_id: str
    event_type: str
    repository: str | None
    project_id: str | None
    action: str | None
    actor: str | None
    branch: str | None
    commit_sha: str | None
    summary: str | None
    status: str
    error_message: str | None
    received_at: datetime
    processed_at: datetime | None


class PaginatedWebhookEvents(BaseModel):
    items: list[WebhookEventOut]
    total: int
    limit: int
    offset: int
