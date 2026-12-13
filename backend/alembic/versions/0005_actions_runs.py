"""Correlate Actions deliveries with dashboard dispatches."""
from alembic import op
import sqlalchemy as sa

revision = "0005_actions_runs"
down_revision = "0004_github_identity"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("pipeline_runs", sa.Column("github_url", sa.String(400)))
    op.create_index("ix_run_github_url", "pipeline_runs", ["project_id", "github_url"], unique=True)


def downgrade():
    op.drop_index("ix_run_github_url", table_name="pipeline_runs")
    op.drop_column("pipeline_runs", "github_url")
