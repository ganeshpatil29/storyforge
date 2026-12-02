"""Add persistent timeline projects, tracks, and media clips."""
from alembic import op
import sqlalchemy as sa


revision = "0012_video_editor_timeline"
down_revision = "0011_3d_animation_scenes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "timelines",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("project_id", sa.String(36), nullable=False),
        sa.Column("episode_id", sa.String(36), nullable=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("revision", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.current_timestamp(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.current_timestamp(), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["episode_id"], ["episodes.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_timelines_project_id", "timelines", ["project_id"])
    op.create_index("ix_timelines_episode_id", "timelines", ["episode_id"])
    op.create_table(
        "timeline_tracks",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("timeline_id", sa.String(36), nullable=False),
        sa.Column("track_order", sa.Integer(), nullable=False),
        sa.Column("track_type", sa.String(24), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("volume", sa.Float(), server_default="1.0", nullable=False),
        sa.Column("muted", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.current_timestamp(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.current_timestamp(), nullable=False),
        sa.ForeignKeyConstraint(["timeline_id"], ["timelines.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("timeline_id", "track_order", name="uq_timeline_track_order"),
    )
    op.create_index("ix_timeline_tracks_timeline_id", "timeline_tracks", ["timeline_id"])
    op.create_table(
        "timeline_clips",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("track_id", sa.String(36), nullable=False),
        sa.Column("clip_order", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("asset_version_id", sa.String(36), nullable=True),
        sa.Column("audio_take_id", sa.String(36), nullable=True),
        sa.Column("source_duration_ms", sa.Integer(), nullable=False),
        sa.Column("source_in_ms", sa.Integer(), server_default="0", nullable=False),
        sa.Column("start_ms", sa.Integer(), server_default="0", nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("volume", sa.Float(), server_default="1.0", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.current_timestamp(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.current_timestamp(), nullable=False),
        sa.CheckConstraint("((asset_version_id IS NOT NULL AND audio_take_id IS NULL) OR (asset_version_id IS NULL AND audio_take_id IS NOT NULL))", name="ck_timeline_clip_one_source"),
        sa.ForeignKeyConstraint(["track_id"], ["timeline_tracks.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["asset_version_id"], ["asset_versions.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["audio_take_id"], ["audio_takes.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("track_id", "clip_order", name="uq_timeline_clip_order"),
    )
    for column in ("track_id", "asset_version_id", "audio_take_id"):
        op.create_index(f"ix_timeline_clips_{column}", "timeline_clips", [column])


def downgrade() -> None:
    for column in ("audio_take_id", "asset_version_id", "track_id"):
        op.drop_index(f"ix_timeline_clips_{column}", table_name="timeline_clips")
    op.drop_table("timeline_clips")
    op.drop_index("ix_timeline_tracks_timeline_id", table_name="timeline_tracks")
    op.drop_table("timeline_tracks")
    op.drop_index("ix_timelines_episode_id", table_name="timelines")
    op.drop_index("ix_timelines_project_id", table_name="timelines")
    op.drop_table("timelines")
