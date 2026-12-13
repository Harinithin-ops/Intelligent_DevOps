from __future__ import annotations

import logging
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.core.config import get_settings

logger = logging.getLogger("intellideploy.db")


class Base(DeclarativeBase):
    pass


def _make_engine(database_url: str | None = None) -> AsyncEngine:
    url = database_url or get_settings().database_url
    kwargs: dict = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs.pop("pool_pre_ping", None)
    return create_async_engine(url, **kwargs)


engine: AsyncEngine = _make_engine()
SessionLocal: async_sessionmaker[AsyncSession] = async_sessionmaker(engine, expire_on_commit=False)


def configure_database(database_url: str) -> None:
    """Reconfigure engine and session factory (used primarily by tests)."""
    global engine, SessionLocal
    engine = _make_engine(database_url)
    SessionLocal = async_sessionmaker(engine, expire_on_commit=False)


def _alembic_config() -> Config:
    backend_dir = Path(__file__).resolve().parents[2]
    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    return cfg


def _bootstrap_and_upgrade_sync(connection) -> None:
    insp = inspect(connection)
    existing_tables = set(insp.get_table_names())
    cfg = _alembic_config()
    cfg.attributes["connection"] = connection

    # If the database already has pre-Alembic Module 01-03 tables without alembic_version,
    # stamp the baseline revision 0001_initial_schema so existing local data is preserved.
    pre_alembic_tables = {"users", "projects", "repositories", "webhook_events"}
    if "alembic_version" not in existing_tables and pre_alembic_tables.issubset(existing_tables):
        logger.info("Detected pre-Alembic schema; stamping baseline 0001_initial_schema to preserve existing data.")
        command.stamp(cfg, "0001_initial_schema")

    command.upgrade(cfg, "head")


async def run_migrations(database_url: str | None = None) -> None:
    url = database_url or get_settings().database_url
    target_engine = engine if database_url is None else _make_engine(url)
    try:
        async with target_engine.begin() as conn:
            if conn.dialect.name == "postgresql":
                await conn.execute(text("SELECT pg_advisory_xact_lock(731804521)"))
            await conn.run_sync(_bootstrap_and_upgrade_sync)
    finally:
        if target_engine is not engine:
            await target_engine.dispose()


async def check_database_health() -> bool:
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False
