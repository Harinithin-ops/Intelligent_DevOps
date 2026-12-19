"""Track Vercel projects independently of shared GitHub repositories."""
from alembic import op
import sqlalchemy as sa

revision = "0007_project_sources"
down_revision = "0006_vercel_connections"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("projects", sa.Column("vercel_project_id", sa.String(128)))
    op.add_column("projects", sa.Column("vercel_repository", sa.String(250)))
    op.create_index("uq_owner_vercel_project", "projects", ["owner_id", "vercel_project_id"], unique=True)


def downgrade():
    op.drop_index("uq_owner_vercel_project", table_name="projects")
    op.drop_column("projects", "vercel_repository")
    op.drop_column("projects", "vercel_project_id")
