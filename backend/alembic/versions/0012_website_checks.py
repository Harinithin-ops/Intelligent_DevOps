"""Store website checks and outage state."""
from alembic import op
import sqlalchemy as sa

revision = "0012_website_checks"
down_revision = "0011_connections"
branch_labels = depends_on = None


def upgrade():
    op.create_table("website_checks",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("target_url", sa.String(500), nullable=False),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False, index=True),
        sa.Column("http_status", sa.Integer()),
        sa.Column("response_time_ms", sa.Float(), nullable=False),
        sa.Column("tls_expires_at", sa.DateTime(timezone=True)),
        sa.Column("healthy", sa.Boolean(), nullable=False),
        sa.Column("error", sa.String(100)))


def downgrade():
    op.drop_table("website_checks")
