"""Private Docker Hub and local engine inventories."""
from alembic import op
import sqlalchemy as sa

revision = "0009_docker_feeds"
down_revision = "0008_shared_sources"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "docker_feeds",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("source", sa.String(12), primary_key=True),
        sa.Column("account", sa.String(64), nullable=False),
        sa.Column("namespace", sa.String(64), nullable=False),
        sa.Column("encrypted_token", sa.String(4096)),
        sa.Column("repository_count", sa.Integer()),
        sa.Column("collector_digest", sa.String(64), unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True)),
        sa.Column("synced_at", sa.DateTime(timezone=True)),
        sa.Column("records", sa.JSON(), nullable=False),
        sa.Column("changes", sa.JSON(), nullable=False),
    )


def downgrade():
    op.drop_table("docker_feeds")
