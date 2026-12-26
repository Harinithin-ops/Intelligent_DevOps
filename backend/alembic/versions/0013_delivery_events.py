"""Store provider delivery timeline events."""
from alembic import op
import sqlalchemy as sa

revision = "0013_delivery_events"
down_revision = "0012_website_checks"
branch_labels = depends_on = None


def upgrade():
    op.add_column("projects", sa.Column("delivery_synced_at", sa.DateTime(timezone=True)))
    op.create_table("delivery_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("repository_id", sa.Uuid(), sa.ForeignKey("repositories.id", ondelete="CASCADE")),
        sa.Column("event_key", sa.String(180), nullable=False),
        sa.Column("stage", sa.String(30), nullable=False),
        sa.Column("commit_sha", sa.String(64)),
        sa.Column("deployment_id", sa.String(128)),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("title", sa.String(250), nullable=False),
        sa.Column("url", sa.String(500)),
        sa.Column("duration_seconds", sa.Float()),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("project_id", "event_key", name="uq_delivery_event"))
    # Earlier versions marked local rollback records successful without provider evidence.
    op.execute("""
        UPDATE deployments SET status = 'succeeded'
        WHERE status = 'rolled_back' AND id IN (
            SELECT previous_deployment_id FROM deployments
            WHERE strategy = 'rollback' AND previous_deployment_id IS NOT NULL
        )
    """)
    op.execute("UPDATE deployments SET status = 'recorded' WHERE strategy = 'rollback' AND status = 'succeeded'")
    op.execute("""
        UPDATE recovery_actions SET status = 'recorded', executed_at = NULL
        WHERE action_type IN ('rollback_deployment', 'restart_container', 'scale_replicas')
          AND status = 'executed'
    """)


def downgrade():
    op.drop_table("delivery_events")
    op.drop_column("projects", "delivery_synced_at")
