"""Store one encrypted Vercel connection per IntelliDeploy user."""
from alembic import op
import sqlalchemy as sa

revision = "0006_vercel_connections"
down_revision = "0005_actions_runs"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "vercel_connections",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("encrypted_token", sa.String(4096), nullable=False),
        sa.Column("team", sa.String(128), nullable=False),
    )


def downgrade():
    op.drop_table("vercel_connections")
