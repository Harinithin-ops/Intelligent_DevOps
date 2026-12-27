"""Docker account inventories and an expiring, upload-only local Engine collector."""
from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db, require_csrf
from app.core.security import check_rate_limit
from app.models.auth import AuditLog, DockerFeed, DockerPairing, User, utcnow
from app.services import docker_hub


def no_store(response: Response):
    response.headers["Cache-Control"] = "private, no-store"


router = APIRouter(prefix="/api/docker", tags=["docker"], dependencies=[Depends(no_store)])
csrf = [Depends(require_csrf)]


class Connect(BaseModel):
    model_config = ConfigDict(extra="forbid")
    account: str = Field(pattern=docker_hub.NAMESPACE)
    namespace: str | None = Field(None, pattern=docker_hub.NAMESPACE)
    mode: Literal["token", "public"]


class EngineRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[a-f0-9]{12,64}$")
    kind: Literal["container", "image"]
    name: str = Field(min_length=1, max_length=350, pattern=r"^[a-zA-Z0-9_./:@<>-]+$")
    image: str | None = Field(None, max_length=350, pattern=r"^[a-zA-Z0-9_./:@<>-]+$")
    state: Literal["running", "paused", "restarting", "created", "exited", "dead", "removing"] | None = None
    size: str | None = Field(None, max_length=32, pattern=r"^[0-9.]+[ ]?[a-zA-Z]+$")
    health: Literal["healthy", "unhealthy", "starting", "none"] | None = None
    restarts: int | None = Field(None, ge=0)
    cpu_percent: float | None = Field(None, ge=0, le=100000, allow_inf_nan=False)
    memory_bytes: int | None = Field(None, ge=0)
    memory_limit_bytes: int | None = Field(None, ge=0)
    digest: str | None = Field(None, pattern=r"^sha256:[a-f0-9]{64}$")


class EngineSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: str = Field(pattern=r"^[A-Za-z0-9._+-]{1,50}$")
    records: list[EngineRecord] = Field(max_length=1000)


def as_utc(value: datetime | None):
    return value.replace(tzinfo=timezone.utc) if value and not value.tzinfo else value


def describe(feed: DockerFeed | None):
    if not feed:
        return None
    online = bool(feed.synced_at and utcnow() - as_utc(feed.synced_at) <= timedelta(seconds=180))
    return {"online": online if feed.source == "engine" else None, "account": feed.account, "namespace": feed.namespace,
            "repository_count": feed.repository_count, "authenticated": bool(feed.encrypted_token), "expires_at": as_utc(feed.expires_at),
            "synced_at": as_utc(feed.synced_at), "records": feed.records, "changes": feed.changes}


def record(feed: DockerFeed, records: list[dict]):
    now = utcnow()
    old = {r["id"]: r for r in feed.records or []}
    new = {r["id"]: r for r in records}
    if len(new) != len(records):
        raise HTTPException(422, "Duplicate inventory record.")
    changed = [key for key in new if key in old and old[key] != new[key]]
    added = [key for key in new if key not in old]
    removed = [key for key in old if key not in new]
    if not feed.synced_at or added or removed or changed:
        names = [new[k]["name"] for k in (added + changed)[:5]] + [old[k]["name"] for k in removed[:5]]
        event = {"id": now.isoformat(), "initial": not feed.synced_at, "added": len(added),
                 "updated": len(changed), "removed": len(removed), "names": names[:5]}
        feed.changes = [event, *(feed.changes or [])][:50]
    feed.records = records
    feed.last_error, feed.credential_expired = None, False
    feed.synced_at = now


def personal(user: User):
    if user.email == "demo@intellideploy.local":
        raise HTTPException(403, "Sign in to a personal account to connect Docker.")


async def limit(db, user: User, action: str):
    allowed, _ = await check_rate_limit(db, f"docker:{action}:{user.id}", 10, 60)
    if not allowed:
        raise HTTPException(429, "Too many Docker requests. Try again in a minute.")


@router.get("")
async def inventories(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rows = (await db.scalars(select(DockerFeed).where(DockerFeed.user_id == user.id))).all()
    feeds = {r.source: describe(r) for r in rows}
    return {"hub": feeds.get("hub"), "engine": feeds.get("engine")}


@router.put("/hub", dependencies=csrf)
async def connect(body: Connect, authorization: str = Header(""), user: User = Depends(get_current_user),
                  db: AsyncSession = Depends(get_db)):
    personal(user)
    await limit(db, user, "connect")
    candidate = DockerFeed(user_id=user.id, source="hub", account=body.account,
                           namespace=body.namespace or body.account)
    if body.mode == "token":
        docker_hub.protect(candidate, authorization)
    elif authorization or body.namespace:
        raise HTTPException(400, "Use only the namespace for a public import.")
    records, count = await docker_hub.repositories(candidate)
    # Replace an existing connection only after the new one has been verified.
    current = await db.get(DockerFeed, (user.id, "hub"), with_for_update=True)
    if current:
        if (current.account, current.namespace, bool(current.encrypted_token)) != (
            candidate.account, candidate.namespace, bool(candidate.encrypted_token)
        ):
            current.changes, current.records, current.synced_at = [], [], None
        current.account, current.namespace = candidate.account, candidate.namespace
        current.encrypted_token = candidate.encrypted_token
    else:
        current = candidate
        db.add(current)
    current.repository_count = count
    record(current, records)
    db.add(AuditLog(user_id=user.id, action="docker.connected", resource_type="docker_hub"))
    await db.commit()
    return describe(current)


@router.post("/hub/sync", dependencies=csrf)
async def sync(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await limit(db, user, "sync")
    feed = await db.get(DockerFeed, (user.id, "hub"))
    if not feed:
        raise HTTPException(404, "Connect Docker Hub first.")
    original = (feed.account, feed.namespace, feed.encrypted_token, feed.synced_at)
    records, count = await docker_hub.repositories(feed)
    current = await db.get(DockerFeed, (user.id, "hub"), with_for_update=True, populate_existing=True)
    if not current or original != (current.account, current.namespace, current.encrypted_token, current.synced_at):
        raise HTTPException(409, "This connection changed. Reload Docker to see the new inventory.")
    current.repository_count = count
    record(current, records)
    await db.commit()
    return describe(current)


@router.get("/hub/{repository}/tags")
async def tags(repository: str, page: int = Query(1, ge=1, le=10000),
               user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    feed = await db.get(DockerFeed, (user.id, "hub"))
    if not feed:
        raise HTTPException(404, "Connect Docker Hub first.")
    return await docker_hub.tags(feed, repository, page)


@router.post("/engine/pair", dependencies=csrf)
async def pair(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    personal(user)
    await limit(db, user, "pair")
    await db.scalar(select(User.id).where(User.id == user.id).with_for_update())
    await db.execute(delete(DockerPairing).where(DockerPairing.user_id == user.id))
    result = await issue_key(db, user.id)
    await db.commit()
    return result


async def issue_key(db, user_id):
    feed = await db.get(DockerFeed, (user_id, "engine"), with_for_update=True)
    if not feed:
        feed = DockerFeed(user_id=user_id, source="engine", account="Docker Engine", namespace="")
        db.add(feed)
    token = secrets.token_urlsafe(32)
    feed.collector_digest = hashlib.sha256(token.encode()).hexdigest()
    feed.expires_at = utcnow() + timedelta(hours=8)
    db.add(AuditLog(user_id=user_id, action="docker.paired", resource_type="docker_engine"))
    await db.flush()
    return {"token": token, "engine": describe(feed)}


class ApproveDevice(BaseModel):
    code: str = Field(pattern=r"^[A-Z2-9]{4}-[A-Z2-9]{4}$")


class PollDevice(BaseModel):
    device_token: str = Field(pattern=r"^[a-zA-Z0-9_-]{43}$")


@router.post("/engine/device/start")
async def start_device(request: Request, db: AsyncSession = Depends(get_db)):
    address = request.client.host if request.client else "unknown"
    allowed, _ = await check_rate_limit(db, f"docker:device:start:{address}", 30, 600)
    if not allowed:
        raise HTTPException(429, "Too many pairing requests. Try again later.")
    now = utcnow()
    await db.execute(delete(DockerPairing).where(DockerPairing.expires_at <= now))
    token = secrets.token_urlsafe(32)
    raw = "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(8))
    code = raw[:4] + "-" + raw[4:]
    db.add(DockerPairing(digest=hashlib.sha256(token.encode()).hexdigest(),
                         code=code, expires_at=now + timedelta(minutes=10)))
    await db.commit()
    return {"code": code, "device_token": token, "expires_in": 600, "interval": 5}


@router.post("/engine/device/approve", dependencies=csrf)
async def approve_device(body: ApproveDevice, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    personal(user)
    await limit(db, user, "device-approve")
    await db.scalar(select(User.id).where(User.id == user.id).with_for_update())
    approved = await db.scalar(update(DockerPairing).where(
        DockerPairing.code == body.code, DockerPairing.user_id.is_(None), DockerPairing.expires_at > utcnow(),
    ).values(user_id=user.id).returning(DockerPairing.digest))
    if not approved:
        raise HTTPException(404, "That code expired, was already used, or was entered incorrectly.")
    await db.commit()
    return {"status": "approved"}


@router.post("/engine/device/poll")
async def poll_device(body: PollDevice, db: AsyncSession = Depends(get_db)):
    digest = hashlib.sha256(body.device_token.encode()).hexdigest()
    pending = await db.get(DockerPairing, digest)
    if not pending or as_utc(pending.expires_at) <= utcnow():
        raise HTTPException(404, "Pairing request expired or was already used.")
    allowed, _ = await check_rate_limit(db, f"docker:device:poll:{digest}", 16, 60)
    if not allowed:
        raise HTTPException(429, "Wait five seconds before checking again.")
    if not pending.user_id:
        return {"status": "pending"}
    user = await db.scalar(select(User).where(User.id == pending.user_id).with_for_update())
    if not user or not user.is_active:
        raise HTTPException(403, "Pairing account is unavailable.")
    claimed = await db.scalar(delete(DockerPairing).where(
        DockerPairing.digest == digest, DockerPairing.user_id == user.id, DockerPairing.expires_at > utcnow(),
    ).returning(DockerPairing.digest).execution_options(synchronize_session=False))
    if not claimed:
        raise HTTPException(404, "Pairing request expired or was already used.")
    await db.execute(delete(DockerPairing).where(DockerPairing.user_id == user.id))
    key = await issue_key(db, user.id)
    await db.commit()
    return {"status": "approved", **key}


@router.post("/engine/snapshot")
async def upload(request: Request, authorization: str = Header(""), db: AsyncSession = Depends(get_db)):
    # This endpoint accepts only a dedicated, write-only agent key. Session cookies have no authority here.
    if not authorization.startswith("Bearer ") or len(authorization) != 50:
        raise HTTPException(401, "Collector key required.")
    digest = hashlib.sha256(authorization[7:].encode()).hexdigest()
    feed = await db.scalar(select(DockerFeed).join(User, User.id == DockerFeed.user_id).where(
        DockerFeed.source == "engine", DockerFeed.collector_digest == digest, User.is_active.is_(True)
    ).with_for_update())
    if not feed or not feed.expires_at or as_utc(feed.expires_at) <= utcnow():
        raise HTTPException(401, "Collector key expired or revoked. Pair again.")
    if feed.synced_at and utcnow() - as_utc(feed.synced_at) < timedelta(seconds=10):
        raise HTTPException(429, "Wait at least ten seconds between uploads.")
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > 1024 * 1024:
            raise HTTPException(413, "Inventory exceeds one megabyte.")
    try:
        snapshot = EngineSnapshot.model_validate_json(bytes(raw))
    except ValidationError:
        raise HTTPException(422, "Invalid Docker inventory. Check collector version and record count.") from None
    rows = []
    for row in snapshot.records:
        if row.kind == "container" and not (row.state and row.image):
            raise HTTPException(422, "A container must include its state and image.")
        # Image names distinguish multiple tags for the same image ID.
        key = f"image:{row.id}:{row.name}" if row.kind == "image" else f"container:{row.id}"
        rows.append({**row.model_dump(), "short_id": row.id[:12], "id": key})
    feed.account = "Docker Engine " + snapshot.version
    record(feed, rows)
    await db.commit()
    return {"accepted": len(rows)}


@router.delete("/{source}", dependencies=csrf)
async def disconnect(source: Literal["hub", "engine"], user: User = Depends(get_current_user),
                     db: AsyncSession = Depends(get_db)):
    if source == "engine":
        await db.scalar(select(User.id).where(User.id == user.id).with_for_update())
        await db.execute(delete(DockerPairing).where(DockerPairing.user_id == user.id))
    feed = await db.get(DockerFeed, (user.id, source), with_for_update=True)
    if feed:
        await db.delete(feed)
        db.add(AuditLog(user_id=user.id, action="docker.disconnected", resource_type="docker_" + source))
    await db.commit()
    return {"disconnected": True}
