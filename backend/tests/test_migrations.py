from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, inspect, text

from app.core.database import run_migrations


@pytest.mark.asyncio
async def test_pre_alembic_schema_upgrade_preserves_existing_data(tmp_path: Path):
    db_file = tmp_path / "legacy_upgrade.db"
    sync_url = f"sqlite:///{db_file.as_posix()}"
    async_url = f"sqlite+aiosqlite:///{db_file.as_posix()}"

    # Simulate an existing Module 01-03 database before Alembic was added
    sync_engine = create_engine(sync_url)
    user_id = uuid4().hex
    project_id = uuid4().hex
    repo_id = uuid4().hex
    event_id = uuid4().hex
    now = datetime.now(timezone.utc).isoformat()

    with sync_engine.begin() as conn:
        conn.execute(text("CREATE TABLE users (id CHAR(32) PRIMARY KEY, email VARCHAR(254) UNIQUE, password_hash VARCHAR(256))"))
        conn.execute(
            text(
                "CREATE TABLE projects (id CHAR(32) PRIMARY KEY, owner_id CHAR(32), name VARCHAR(120), description VARCHAR(500), created_at DATETIME)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE repositories (id CHAR(32) PRIMARY KEY, project_id CHAR(32), provider VARCHAR(30), full_name VARCHAR(250) UNIQUE, html_url VARCHAR(500), created_at DATETIME)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE webhook_events (id CHAR(32) PRIMARY KEY, delivery_id VARCHAR(100) UNIQUE, event_type VARCHAR(100), repository VARCHAR(250), payload JSON, received_at DATETIME, status VARCHAR(30))"
            )
        )
        conn.execute(
            text("INSERT INTO users (id, email, password_hash) VALUES (:id, 'legacy@example.com', 'hash')"),
            {"id": user_id},
        )
        conn.execute(
            text("INSERT INTO projects (id, owner_id, name, description, created_at) VALUES (:id, :owner, 'Legacy App', 'Preserved', :ts)"),
            {"id": project_id, "owner": user_id, "ts": now},
        )
        conn.execute(
            text("INSERT INTO repositories (id, project_id, provider, full_name, html_url, created_at) VALUES (:id, :pid, 'github', 'org/legacy', 'https://github.com/org/legacy', :ts)"),
            {"id": repo_id, "pid": project_id, "ts": now},
        )
        conn.execute(
            text("INSERT INTO webhook_events (id, delivery_id, event_type, repository, payload, received_at, status) VALUES (:id, 'deliv-1', 'push', 'org/legacy', '{}', :ts, 'received')"),
            {"id": event_id, "ts": now},
        )
    sync_engine.dispose()

    # Run migrations — should stamp 0001 and upgrade through 0002 & 0003 without data loss
    await run_migrations(async_url)

    verify_engine = create_engine(sync_url)
    with verify_engine.connect() as conn:
        insp = inspect(conn)
        tables = set(insp.get_table_names())
        assert {"alembic_version", "user_sessions", "audit_logs", "pipelines", "deployments", "incidents"}.issubset(tables)

        user_row = conn.execute(text("SELECT email, role FROM users WHERE id = :id"), {"id": user_id}).fetchone()
        assert user_row is not None and user_row[0] == "legacy@example.com" and user_row[1] == "operator"

        proj_row = conn.execute(text("SELECT name, environment FROM projects WHERE id = :id"), {"id": project_id}).fetchone()
        assert proj_row is not None and proj_row[0] == "Legacy App" and proj_row[1] == "staging"

        assert conn.execute(text("SELECT github_repo_id, access_expires_at FROM repositories WHERE id = :id"),
                            {"id": repo_id}).one() == (None, None)
        ev_row = conn.execute(text("SELECT delivery_id FROM webhook_events WHERE id = :id"), {"id": event_id}).fetchone()
        assert ev_row is not None and ev_row[0] == "deliv-1"
    verify_engine.dispose()
