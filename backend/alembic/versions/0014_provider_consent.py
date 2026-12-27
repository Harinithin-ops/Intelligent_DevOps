"""Store provider grants and one-time approval requests."""
from alembic import op
import sqlalchemy as sa

revision = "0014_provider_consent"
down_revision = "0013_delivery_events"
branch_labels = depends_on = None


def upgrade():
    op.add_column("github_connections", sa.Column("installation_id", sa.String(128)))
    op.add_column("github_connections", sa.Column("encrypted_refresh_token", sa.String(4096)))
    op.add_column("github_connections", sa.Column("access_expires_at", sa.DateTime(timezone=True)))
    op.add_column("vercel_connections", sa.Column("installation_id", sa.String(128)))
    op.create_table(
        "provider_consents",
        sa.Column("digest", sa.String(64), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("provider", sa.String(16), nullable=False),
        sa.Column("verifier", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False, index=True),
    )
    op.create_table(
        "docker_pairings",
        sa.Column("digest", sa.String(64), primary_key=True),
        sa.Column("code", sa.String(12), nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False, index=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), index=True),
    )


def downgrade():
    op.drop_table("docker_pairings")
    op.drop_table("provider_consents")
    op.drop_column("vercel_connections", "installation_id")
    op.drop_column("github_connections", "access_expires_at")
    op.drop_column("github_connections", "encrypted_refresh_token")
    op.drop_column("github_connections", "installation_id")
