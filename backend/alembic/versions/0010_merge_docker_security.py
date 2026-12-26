"""Join the local Docker and security migrations."""
revision = "0010_merge_docker_security"
down_revision = ("0009_security_access", "0009_docker_feeds")
branch_labels = None
depends_on = None


def upgrade():
    pass


def downgrade():
    pass
