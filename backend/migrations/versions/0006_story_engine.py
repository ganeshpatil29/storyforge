"""Add versioned structured story records and story approval references."""
from alembic import op
import sqlalchemy as sa


revision = "0006_story_engine"
down_revision = "0005_recoverable_jobs_approvals"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "stories",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("episode_id", sa.String(length=36), nullable=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("current_version", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["episode_id"], ["episodes.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_stories_project_id", "stories", ["project_id"])
    op.create_index("ix_stories_episode_id", "stories", ["episode_id"])
    op.create_table(
        "story_versions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("story_id", sa.String(length=36), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("input_data", sa.JSON(), nullable=False),
        sa.Column("content", sa.JSON(), nullable=False),
        sa.Column("provider_key", sa.String(length=80), nullable=False),
        sa.Column("provider_model", sa.String(length=200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["story_id"], ["stories.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("story_id", "version_number", name="uq_story_version_number"),
    )
    op.create_index("ix_story_versions_story_id", "story_versions", ["story_id"])
    with op.batch_alter_table("approvals") as batch:
        batch.add_column(sa.Column("story_version_id", sa.String(length=36), nullable=True))
        batch.create_foreign_key("fk_approvals_story_version_id_story_versions", "story_versions", ["story_version_id"], ["id"], ondelete="RESTRICT")
    op.create_index("ix_approvals_story_version_id", "approvals", ["story_version_id"])


def downgrade() -> None:
    op.drop_index("ix_approvals_story_version_id", table_name="approvals")
    with op.batch_alter_table("approvals") as batch:
        batch.drop_constraint("fk_approvals_story_version_id_story_versions", type_="foreignkey")
        batch.drop_column("story_version_id")
    op.drop_index("ix_story_versions_story_id", table_name="story_versions")
    op.drop_table("story_versions")
    op.drop_index("ix_stories_episode_id", table_name="stories")
    op.drop_index("ix_stories_project_id", table_name="stories")
    op.drop_table("stories")
