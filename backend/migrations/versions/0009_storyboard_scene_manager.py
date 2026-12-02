"""Add versioned storyboards, ordered scenes, shots, and exact approvals."""
from alembic import op
import sqlalchemy as sa


revision = "0009_storyboard_scene_manager"
down_revision = "0008_character_location_studio"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "storyboards",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("episode_id", sa.String(36), nullable=False),
        sa.Column("current_version", sa.Integer(), server_default="0", nullable=False),
        sa.Column("source_story_version_id", sa.String(36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["episode_id"], ["episodes.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_story_version_id"], ["story_versions.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("episode_id", name="uq_storyboard_episode"),
    )
    op.create_index("ix_storyboards_episode_id", "storyboards", ["episode_id"])
    op.create_index("ix_storyboards_source_story_version_id", "storyboards", ["source_story_version_id"])
    op.create_table(
        "storyboard_versions",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("storyboard_id", sa.String(36), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("source_story_version_id", sa.String(36), nullable=True),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["storyboard_id"], ["storyboards.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_story_version_id"], ["story_versions.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("storyboard_id", "version_number", name="uq_storyboard_version_number"),
    )
    op.create_index("ix_storyboard_versions_storyboard_id", "storyboard_versions", ["storyboard_id"])
    op.create_index("ix_storyboard_versions_source_story_version_id", "storyboard_versions", ["source_story_version_id"])
    op.create_table(
        "production_scenes",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("storyboard_id", sa.String(36), nullable=False),
        sa.Column("scene_order", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("location_id", sa.String(36), nullable=True),
        sa.Column("location_name", sa.String(200), server_default="", nullable=False),
        sa.Column("time_of_day", sa.String(80), server_default="", nullable=False),
        sa.Column("description", sa.Text(), server_default="", nullable=False),
        sa.Column("duration_seconds", sa.Integer(), server_default="0", nullable=False),
        sa.Column("dialogue", sa.JSON(), nullable=False),
        sa.Column("narration", sa.JSON(), nullable=False),
        sa.Column("sound_requirements", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["storyboard_id"], ["storyboards.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["location_id"], ["locations.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("storyboard_id", "scene_order", name="uq_scene_storyboard_order"),
    )
    op.create_index("ix_production_scenes_storyboard_id", "production_scenes", ["storyboard_id"])
    op.create_index("ix_production_scenes_location_id", "production_scenes", ["location_id"])
    op.create_table(
        "scene_characters",
        sa.Column("scene_id", sa.String(36), nullable=False),
        sa.Column("character_id", sa.String(36), nullable=False),
        sa.ForeignKeyConstraint(["scene_id"], ["production_scenes.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["character_id"], ["characters.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("scene_id", "character_id"),
        sa.UniqueConstraint("scene_id", "character_id", name="uq_scene_character"),
    )
    op.create_table(
        "storyboard_shots",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("scene_id", sa.String(36), nullable=False),
        sa.Column("shot_order", sa.Integer(), nullable=False),
        sa.Column("camera_angle", sa.String(120), server_default="", nullable=False),
        sa.Column("camera_movement", sa.String(120), server_default="", nullable=False),
        sa.Column("shot_size", sa.String(80), server_default="", nullable=False),
        sa.Column("character_positions", sa.JSON(), nullable=False),
        sa.Column("action", sa.Text(), server_default="", nullable=False),
        sa.Column("expression", sa.String(300), server_default="", nullable=False),
        sa.Column("duration_seconds", sa.Integer(), server_default="0", nullable=False),
        sa.Column("storyboard_asset_version_id", sa.String(36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["scene_id"], ["production_scenes.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["storyboard_asset_version_id"], ["asset_versions.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("scene_id", "shot_order", name="uq_shot_scene_order"),
    )
    op.create_index("ix_storyboard_shots_scene_id", "storyboard_shots", ["scene_id"])
    op.create_index("ix_storyboard_shots_storyboard_asset_version_id", "storyboard_shots", ["storyboard_asset_version_id"])
    with op.batch_alter_table("approvals") as batch:
        batch.add_column(sa.Column("storyboard_version_id", sa.String(36), nullable=True))
        batch.create_index("ix_approvals_storyboard_version_id", ["storyboard_version_id"])
        batch.create_foreign_key("fk_approvals_storyboard_version_id_storyboard_versions", "storyboard_versions", ["storyboard_version_id"], ["id"], ondelete="SET NULL")


def downgrade() -> None:
    with op.batch_alter_table("approvals") as batch:
        batch.drop_constraint("fk_approvals_storyboard_version_id_storyboard_versions", type_="foreignkey")
        batch.drop_index("ix_approvals_storyboard_version_id")
        batch.drop_column("storyboard_version_id")
    for index, table in (
        ("ix_storyboard_shots_storyboard_asset_version_id", "storyboard_shots"),
        ("ix_storyboard_shots_scene_id", "storyboard_shots"),
        ("ix_production_scenes_location_id", "production_scenes"),
        ("ix_production_scenes_storyboard_id", "production_scenes"),
        ("ix_storyboard_versions_source_story_version_id", "storyboard_versions"),
        ("ix_storyboard_versions_storyboard_id", "storyboard_versions"),
        ("ix_storyboards_source_story_version_id", "storyboards"),
        ("ix_storyboards_episode_id", "storyboards"),
    ):
        op.drop_index(index, table_name=table)
    op.drop_table("storyboard_shots")
    op.drop_table("scene_characters")
    op.drop_table("production_scenes")
    op.drop_table("storyboard_versions")
    op.drop_table("storyboards")
