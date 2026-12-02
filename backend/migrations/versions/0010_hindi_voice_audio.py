"""Add project voice profiles and versioned generated audio takes."""
from alembic import op
import sqlalchemy as sa


revision = "0010_hindi_voice_audio"
down_revision = "0009_storyboard_scene_manager"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "voice_profiles",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("project_id", sa.String(36), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("provider_key", sa.String(40), server_default="piper", nullable=False),
        sa.Column("language", sa.String(20), server_default="hi-IN", nullable=False),
        sa.Column("model_path", sa.String(1024), nullable=False),
        sa.Column("config_path", sa.String(1024), nullable=False),
        sa.Column("license_label", sa.String(200), nullable=False),
        sa.Column("model_card_path", sa.String(1024), nullable=True),
        sa.Column("license_reviewed", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.current_timestamp(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.current_timestamp(), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("project_id", "name", name="uq_voice_profile_project_name"),
    )
    op.create_index("ix_voice_profiles_project_id", "voice_profiles", ["project_id"])
    op.create_table(
        "audio_takes",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("project_id", sa.String(36), nullable=False),
        sa.Column("episode_id", sa.String(36), nullable=True),
        sa.Column("character_id", sa.String(36), nullable=True),
        sa.Column("voice_profile_id", sa.String(36), nullable=False),
        sa.Column("asset_id", sa.String(36), nullable=False),
        sa.Column("asset_version_id", sa.String(36), nullable=False),
        sa.Column("subtitle_asset_version_id", sa.String(36), nullable=True),
        sa.Column("job_id", sa.String(36), nullable=True),
        sa.Column("line_id", sa.String(36), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("test_category", sa.String(32), nullable=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("source_text", sa.Text(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("sample_rate", sa.Integer(), nullable=False),
        sa.Column("timings", sa.JSON(), nullable=False),
        sa.Column("provider_version", sa.String(200), nullable=False),
        sa.Column("voice_license", sa.String(200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.current_timestamp(), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["episode_id"], ["episodes.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["character_id"], ["characters.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["voice_profile_id"], ["voice_profiles.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["asset_id"], ["assets.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["asset_version_id"], ["asset_versions.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["subtitle_asset_version_id"], ["asset_versions.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["job_id"], ["jobs.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("line_id", "version_number", name="uq_audio_take_line_version"),
    )
    for column in ("project_id", "episode_id", "character_id", "voice_profile_id", "asset_id", "asset_version_id", "subtitle_asset_version_id", "job_id", "line_id"):
        op.create_index(f"ix_audio_takes_{column}", "audio_takes", [column])


def downgrade() -> None:
    for column in ("line_id", "job_id", "subtitle_asset_version_id", "asset_version_id", "asset_id", "voice_profile_id", "character_id", "episode_id", "project_id"):
        op.drop_index(f"ix_audio_takes_{column}", table_name="audio_takes")
    op.drop_table("audio_takes")
    op.drop_index("ix_voice_profiles_project_id", table_name="voice_profiles")
    op.drop_table("voice_profiles")
