"""Persist provider health, encrypted GitHub credentials and project image references."""
from alembic import op
import sqlalchemy as sa

revision = "0011_connections"
down_revision = "0010_merge_docker_security"
branch_labels = depends_on = None


def upgrade():
    op.create_table("github_connections",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("account", sa.String(64), nullable=False),
        sa.Column("encrypted_token", sa.String(4096), nullable=False),
        sa.Column("synced_at", sa.DateTime(timezone=True), nullable=False))
    for table in ("github_connections", "vercel_connections", "docker_feeds"):
        op.add_column(table, sa.Column("last_error", sa.String(300)))
        op.add_column(table, sa.Column("credential_expired", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("vercel_connections", sa.Column("synced_at", sa.DateTime(timezone=True)))
    op.add_column("projects", sa.Column("docker_image", sa.String(350)))


def downgrade():
    op.drop_column("projects", "docker_image")
    op.drop_column("vercel_connections", "synced_at")
    for table in ("vercel_connections", "docker_feeds"):
        op.drop_column(table, "credential_expired")
        op.drop_column(table, "last_error")
    op.drop_table("github_connections")
