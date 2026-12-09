"""Store GitHub identity for OAuth sign-in.

Revision ID: 0004_github_identity
Revises: 0003_devops_modules
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0004_github_identity"
down_revision = "0003_devops_modules"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("github_user_id", sa.String(length=32), nullable=True))
    op.create_index("ix_users_github_user_id", "users", ["github_user_id"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_users_github_user_id", table_name="users")
    op.drop_column("users", "github_user_id")
