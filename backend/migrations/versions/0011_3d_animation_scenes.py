"""Persist versioned animation scenes and pinned character/location assets."""
from alembic import op
import sqlalchemy as sa


revision = "0011_3d_animation_scenes"
down_revision = "0010_hindi_voice_audio"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "animation_scenes",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("project_id", sa.String(36), nullable=False),
        sa.Column("episode_id", sa.String(36), nullable=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("character_asset_version_id", sa.String(36), nullable=False),
        sa.Column("location_asset_version_id", sa.String(36), nullable=False),
        sa.Column("current_version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("scene_config", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.current_timestamp(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.current_timestamp(), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["episode_id"], ["episodes.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["character_asset_version_id"], ["asset_versions.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["location_asset_version_id"], ["asset_versions.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    for column in ("project_id", "episode_id", "character_asset_version_id", "location_asset_version_id"):
        op.create_index(f"ix_animation_scenes_{column}", "animation_scenes", [column])
    op.create_table(
        "animation_scene_versions",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("scene_id", sa.String(36), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.current_timestamp(), nullable=False),
        sa.ForeignKeyConstraint(["scene_id"], ["animation_scenes.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("scene_id", "version_number", name="uq_animation_scene_version_number"),
    )
    op.create_index("ix_animation_scene_versions_scene_id", "animation_scene_versions", ["scene_id"])


def downgrade() -> None:
    op.drop_index("ix_animation_scene_versions_scene_id", table_name="animation_scene_versions")
    op.drop_table("animation_scene_versions")
    for column in ("location_asset_version_id", "character_asset_version_id", "episode_id", "project_id"):
        op.drop_index(f"ix_animation_scenes_{column}", table_name="animation_scenes")
    op.drop_table("animation_scenes")
