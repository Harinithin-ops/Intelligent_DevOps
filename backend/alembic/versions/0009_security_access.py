"""Require GitHub verification for existing and new attachments."""
from alembic import op
import sqlalchemy as sa

revision = "0009_security_access"
down_revision = "0008_shared_sources"
branch_labels = None
depends_on = None


def upgrade():
    for table in ("pipelines", "pipeline_runs", "deployments"):
        op.add_column(table, sa.Column("webhook_repo_id", sa.String(32)))
    op.execute("UPDATE pipeline_runs SET webhook_repo_id = 'unverified' WHERE trigger_source = 'github_webhook'")
    op.execute("UPDATE pipelines SET webhook_repo_id = 'unverified' WHERE id IN "
               "(SELECT pipeline_id FROM pipeline_runs WHERE webhook_repo_id = 'unverified')")
    op.execute("UPDATE deployments SET webhook_repo_id = 'unverified' WHERE strategy = 'github-deployment'")
    op.add_column("repositories", sa.Column("access_expires_at", sa.DateTime(timezone=True)))
    op.add_column("repositories", sa.Column("github_repo_id", sa.String(32)))
    op.create_index("ix_repositories_github_repo_id", "repositories", ["github_repo_id"])
    op.create_table("github_link_challenges",
        sa.Column("digest", sa.String(64), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("github_id", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False, index=True))
    op.create_table("rate_buckets",
        sa.Column("key", sa.String(120), primary_key=True),
        sa.Column("ends_at", sa.Integer(), nullable=False, index=True),
        sa.Column("attempts", sa.Integer(), nullable=False))


def downgrade():
    for table in ("pipelines", "pipeline_runs", "deployments"):
        op.drop_column(table, "webhook_repo_id")
    op.drop_table("rate_buckets")
    op.drop_table("github_link_challenges")
    op.drop_index("ix_repositories_github_repo_id", table_name="repositories")
    op.drop_column("repositories", "access_expires_at")
    op.drop_column("repositories", "github_repo_id")
