"""Add versioned timeline video export history."""
from alembic import op
import sqlalchemy as sa

revision = "0013_video_rendering_exports"
down_revision = "0012_video_editor_timeline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "video_exports",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("project_id", sa.String(36), nullable=False),
        sa.Column("timeline_id", sa.String(36), nullable=False),
        sa.Column("job_id", sa.String(36), nullable=False),
        sa.Column("timeline_revision", sa.Integer(), nullable=False),
        sa.Column("settings", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(24), server_default="queued", nullable=False),
        sa.Column("progress", sa.Integer(), server_default="0", nullable=False),
        sa.Column("output_asset_id", sa.String(36), nullable=True),
        sa.Column("output_asset_version_id", sa.String(36), nullable=True),
        sa.Column("subtitle_asset_id", sa.String(36), nullable=True),
        sa.Column("subtitle_asset_version_id", sa.String(36), nullable=True),
        sa.Column("metadata_asset_id", sa.String(36), nullable=True),
        sa.Column("metadata_asset_version_id", sa.String(36), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.current_timestamp(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.current_timestamp(), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["timeline_id"], ["timelines.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["job_id"], ["jobs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["output_asset_id"], ["assets.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["output_asset_version_id"], ["asset_versions.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["subtitle_asset_id"], ["assets.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["subtitle_asset_version_id"], ["asset_versions.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["metadata_asset_id"], ["assets.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["metadata_asset_version_id"], ["asset_versions.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("job_id", name="uq_video_exports_job_id"),
    )
    for column in ("project_id", "timeline_id", "job_id", "status", "output_asset_id", "output_asset_version_id", "subtitle_asset_id", "subtitle_asset_version_id", "metadata_asset_id", "metadata_asset_version_id"):
        op.create_index(f"ix_video_exports_{column}", "video_exports", [column])


def downgrade() -> None:
    for column in ("project_id", "timeline_id", "job_id", "status", "output_asset_id", "output_asset_version_id", "subtitle_asset_id", "subtitle_asset_version_id", "metadata_asset_id", "metadata_asset_version_id"):
        op.drop_index(f"ix_video_exports_{column}", table_name="video_exports")
    op.drop_table("video_exports")
