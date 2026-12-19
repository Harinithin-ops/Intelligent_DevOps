"""Allow multiple deployments of a repository within one workspace."""
from alembic import op
import sqlalchemy as sa

revision = "0008_shared_sources"
down_revision = "0007_project_sources"
branch_labels = None
depends_on = None


def upgrade():
    inspector = sa.inspect(op.get_bind())
    with op.batch_alter_table("repositories") as batch:
        for constraint in inspector.get_unique_constraints("repositories"):
            if constraint["column_names"] == ["full_name"]:
                batch.drop_constraint(constraint["name"], type_="unique")
        for index in inspector.get_indexes("repositories"):
            if index["unique"] and not index.get("duplicates_constraint") and index["column_names"] == ["full_name"]:
                batch.drop_index(index["name"])
        batch.create_unique_constraint("uq_repo_project", ["full_name", "project_id"])


def downgrade():
    with op.batch_alter_table("repositories") as batch:
        batch.drop_constraint("uq_repo_project", type_="unique")
        batch.create_unique_constraint("uq_repositories_full_name", ["full_name"])
