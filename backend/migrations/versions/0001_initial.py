"""Initial StoryForge entities."""
from alembic import op

import sqlalchemy as sa

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    ts = sa.DateTime(timezone=True)
    op.create_table("projects", sa.Column("id", sa.String(36), primary_key=True), sa.Column("name", sa.String(160), nullable=False), sa.Column("description", sa.Text()), sa.Column("status", sa.String(24), nullable=False), sa.Column("created_at", ts, nullable=False), sa.Column("updated_at", ts, nullable=False))
    op.create_table("episodes", sa.Column("id", sa.String(36), primary_key=True), sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False), sa.Column("number", sa.Integer(), nullable=False), sa.Column("title", sa.String(200), nullable=False), sa.Column("status", sa.String(24), nullable=False), sa.Column("created_at", ts, nullable=False), sa.Column("updated_at", ts, nullable=False), sa.UniqueConstraint("project_id", "number", name="uq_episode_project_number"))
    op.create_index("ix_episodes_project_id", "episodes", ["project_id"])
    op.create_table("settings", sa.Column("key", sa.String(120), primary_key=True), sa.Column("value", sa.JSON()), sa.Column("created_at", ts, nullable=False), sa.Column("updated_at", ts, nullable=False))
    op.create_table("providers", sa.Column("id", sa.String(36), primary_key=True), sa.Column("key", sa.String(80), nullable=False, unique=True), sa.Column("kind", sa.String(40), nullable=False), sa.Column("enabled", sa.Boolean(), nullable=False), sa.Column("configuration", sa.JSON(), nullable=False), sa.Column("created_at", ts, nullable=False), sa.Column("updated_at", ts, nullable=False))
    op.create_table("jobs", sa.Column("id", sa.String(36), primary_key=True), sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="SET NULL")), sa.Column("episode_id", sa.String(36), sa.ForeignKey("episodes.id", ondelete="SET NULL")), sa.Column("kind", sa.String(80), nullable=False), sa.Column("status", sa.String(24), nullable=False), sa.Column("progress", sa.Integer(), nullable=False), sa.Column("input_data", sa.JSON(), nullable=False), sa.Column("output_data", sa.JSON()), sa.Column("created_at", ts, nullable=False), sa.Column("updated_at", ts, nullable=False))
    op.create_index("ix_jobs_project_id", "jobs", ["project_id"])
    op.create_index("ix_jobs_episode_id", "jobs", ["episode_id"])
    op.create_index("ix_jobs_status", "jobs", ["status"])
    op.create_table("job_events", sa.Column("id", sa.String(36), primary_key=True), sa.Column("job_id", sa.String(36), sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False), sa.Column("event_type", sa.String(40), nullable=False), sa.Column("message", sa.Text(), nullable=False), sa.Column("details", sa.JSON(), nullable=False), sa.Column("created_at", ts, nullable=False))
    op.create_index("ix_job_events_job_id", "job_events", ["job_id"])
    op.create_table("approvals", sa.Column("id", sa.String(36), primary_key=True), sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False), sa.Column("episode_id", sa.String(36), sa.ForeignKey("episodes.id", ondelete="SET NULL")), sa.Column("job_id", sa.String(36), sa.ForeignKey("jobs.id", ondelete="SET NULL")), sa.Column("artifact_type", sa.String(60), nullable=False), sa.Column("artifact_version", sa.String(80), nullable=False), sa.Column("decision", sa.String(24), nullable=False), sa.Column("feedback", sa.Text()), sa.Column("created_at", ts, nullable=False), sa.Column("updated_at", ts, nullable=False))
    op.create_index("ix_approvals_project_id", "approvals", ["project_id"])
    op.create_index("ix_approvals_episode_id", "approvals", ["episode_id"])
    op.create_index("ix_approvals_job_id", "approvals", ["job_id"])


def downgrade() -> None:
    op.drop_index("ix_approvals_job_id", table_name="approvals")
    op.drop_index("ix_approvals_episode_id", table_name="approvals")
    op.drop_index("ix_approvals_project_id", table_name="approvals")
    op.drop_table("approvals")
    op.drop_index("ix_job_events_job_id", table_name="job_events")
    op.drop_table("job_events")
    op.drop_index("ix_jobs_status", table_name="jobs")
    op.drop_index("ix_jobs_episode_id", table_name="jobs")
    op.drop_index("ix_jobs_project_id", table_name="jobs")
    op.drop_table("jobs")
    op.drop_table("providers")
    op.drop_table("settings")
    op.drop_index("ix_episodes_project_id", table_name="episodes")
    op.drop_table("episodes")
    op.drop_table("projects")
