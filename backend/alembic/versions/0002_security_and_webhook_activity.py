"""Add security hardening, sessions, audit logs, and webhook activity fields.

Revision ID: 0002_security_webhooks
Revises: 0001_initial_schema
Create Date: 2026-12-02 00:01:00
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0002_security_webhooks"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def _existing_columns(table_name: str) -> set[str]:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    return {col["name"] for col in insp.get_columns(table_name)}


def _existing_tables() -> set[str]:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    return set(insp.get_table_names())


def upgrade() -> None:
    tables = _existing_tables()

    user_cols = _existing_columns("users")
    if "role" not in user_cols:
        op.add_column("users", sa.Column("role", sa.String(length=30), nullable=False, server_default="operator"))
    if "is_active" not in user_cols:
        op.add_column("users", sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()))
    if "failed_login_attempts" not in user_cols:
        op.add_column("users", sa.Column("failed_login_attempts", sa.Integer(), nullable=False, server_default="0"))
    if "locked_until" not in user_cols:
        op.add_column("users", sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True))
    if "created_at" not in user_cols:
        op.add_column("users", sa.Column("created_at", sa.DateTime(timezone=True), nullable=True))
    if "updated_at" not in user_cols:
        op.add_column("users", sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True))

    project_cols = _existing_columns("projects")
    if "owner_id" not in project_cols:
        op.add_column("projects", sa.Column("owner_id", sa.Uuid(as_uuid=True), nullable=True))
    if "health_url" not in project_cols:
        op.add_column("projects", sa.Column("health_url", sa.String(length=500), nullable=True))
    if "environment" not in project_cols:
        op.add_column("projects", sa.Column("environment", sa.String(length=40), nullable=False, server_default="staging"))
    if "updated_at" not in project_cols:
        op.add_column("projects", sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True))

    repo_cols = _existing_columns("repositories")
    if "default_branch" not in repo_cols:
        op.add_column("repositories", sa.Column("default_branch", sa.String(length=100), nullable=False, server_default="main"))
    if "updated_at" not in repo_cols:
        op.add_column("repositories", sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True))

    webhook_cols = _existing_columns("webhook_events")
    if "project_id" not in webhook_cols:
        op.add_column("webhook_events", sa.Column("project_id", sa.Uuid(as_uuid=True), nullable=True))
    if "repository_id" not in webhook_cols:
        op.add_column("webhook_events", sa.Column("repository_id", sa.Uuid(as_uuid=True), nullable=True))
    if "action" not in webhook_cols:
        op.add_column("webhook_events", sa.Column("action", sa.String(length=80), nullable=True))
    if "actor" not in webhook_cols:
        op.add_column("webhook_events", sa.Column("actor", sa.String(length=120), nullable=True))
    if "branch" not in webhook_cols:
        op.add_column("webhook_events", sa.Column("branch", sa.String(length=120), nullable=True))
    if "commit_sha" not in webhook_cols:
        op.add_column("webhook_events", sa.Column("commit_sha", sa.String(length=64), nullable=True))
    if "summary" not in webhook_cols:
        op.add_column("webhook_events", sa.Column("summary", sa.String(length=500), nullable=True))
    if "processed_at" not in webhook_cols:
        op.add_column("webhook_events", sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True))
    if "error_message" not in webhook_cols:
        op.add_column("webhook_events", sa.Column("error_message", sa.String(length=500), nullable=True))

    if "user_sessions" not in tables:
        op.create_table(
            "user_sessions",
            sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
            sa.Column("jti", sa.String(length=64), nullable=False),
            sa.Column("user_id", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_user_sessions_jti", "user_sessions", ["jti"], unique=True)
        op.create_index("ix_user_sessions_user_id", "user_sessions", ["user_id"], unique=False)

    if "audit_logs" not in tables:
        op.create_table(
            "audit_logs",
            sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
            sa.Column("user_id", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("action", sa.String(length=100), nullable=False),
            sa.Column("resource_type", sa.String(length=60), nullable=False),
            sa.Column("resource_id", sa.String(length=100), nullable=True),
            sa.Column("detail", sa.String(length=500), nullable=True),
            sa.Column("ip_address", sa.String(length=64), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_audit_logs_user_id", "audit_logs", ["user_id"], unique=False)
        op.create_index("ix_audit_logs_action", "audit_logs", ["action"], unique=False)
        op.create_index("ix_audit_logs_created_at", "audit_logs", ["created_at"], unique=False)


def downgrade() -> None:
    op.drop_table("audit_logs")
    op.drop_table("user_sessions")
    with op.batch_alter_table("webhook_events") as batch_op:
        for col in ("error_message", "processed_at", "summary", "commit_sha", "branch", "actor", "action", "repository_id", "project_id"):
            batch_op.drop_column(col)
    with op.batch_alter_table("repositories") as batch_op:
        for col in ("updated_at", "default_branch"):
            batch_op.drop_column(col)
    with op.batch_alter_table("projects") as batch_op:
        for col in ("updated_at", "environment", "health_url"):
            batch_op.drop_column(col)
    with op.batch_alter_table("users") as batch_op:
        for col in ("updated_at", "created_at", "locked_until", "failed_login_attempts", "is_active", "role"):
            batch_op.drop_column(col)
