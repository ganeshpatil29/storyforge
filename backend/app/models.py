from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import Boolean, CheckConstraint, DateTime, Float, ForeignKey, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def new_id() -> str:
    return str(uuid4())


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc, nullable=False)


class Project(TimestampMixin, Base):
    __tablename__ = "projects"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(24), default="active", nullable=False)
    language: Mapped[str] = mapped_column(String(20), default="hi", nullable=False)
    genre: Mapped[str] = mapped_column(String(80), default="drama", nullable=False)
    target_duration_minutes: Mapped[int] = mapped_column(Integer, default=15, nullable=False)
    creative_guidelines: Mapped[str] = mapped_column(Text, default="", nullable=False)
    episodes: Mapped[list["Episode"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    assets: Mapped[list["Asset"]] = relationship(back_populates="project")


class Episode(TimestampMixin, Base):
    __tablename__ = "episodes"
    __table_args__ = (UniqueConstraint("project_id", "number", name="uq_episode_project_number"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="draft", nullable=False)
    synopsis: Mapped[str | None] = mapped_column(Text)
    target_duration_minutes: Mapped[int | None] = mapped_column(Integer)
    project: Mapped[Project] = relationship(back_populates="episodes")


class AppSetting(TimestampMixin, Base):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(120), primary_key=True)
    value: Mapped[dict | list | str | int | float | bool | None] = mapped_column(JSON, nullable=True)


class Provider(TimestampMixin, Base):
    __tablename__ = "providers"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    key: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    configuration: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)


class Story(TimestampMixin, Base):
    __tablename__ = "stories"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    episode_id: Mapped[str | None] = mapped_column(ForeignKey("episodes.id", ondelete="SET NULL"), index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    current_version: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    versions: Mapped[list["StoryVersion"]] = relationship(back_populates="story", cascade="all, delete-orphan", order_by="StoryVersion.version_number")


class StoryVersion(Base):
    __tablename__ = "story_versions"
    __table_args__ = (UniqueConstraint("story_id", "version_number", name="uq_story_version_number"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    story_id: Mapped[str] = mapped_column(ForeignKey("stories.id", ondelete="CASCADE"), nullable=False, index=True)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    input_data: Mapped[dict] = mapped_column(JSON, nullable=False)
    content: Mapped[dict] = mapped_column(JSON, nullable=False)
    provider_key: Mapped[str] = mapped_column(String(80), nullable=False)
    provider_model: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)
    story: Mapped[Story] = relationship(back_populates="versions")


class Character(TimestampMixin, Base):
    __tablename__ = "characters"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    current_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)


class CharacterVersion(Base):
    __tablename__ = "character_versions"
    __table_args__ = (UniqueConstraint("character_id", "version_number", name="uq_character_version_number"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    character_id: Mapped[str] = mapped_column(ForeignKey("characters.id", ondelete="CASCADE"), nullable=False, index=True)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    profile: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)


class CharacterCostume(TimestampMixin, Base):
    __tablename__ = "character_costumes"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    character_id: Mapped[str] = mapped_column(ForeignKey("characters.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    current_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)


class CostumeVersion(Base):
    __tablename__ = "costume_versions"
    __table_args__ = (UniqueConstraint("costume_id", "version_number", name="uq_costume_version_number"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    costume_id: Mapped[str] = mapped_column(ForeignKey("character_costumes.id", ondelete="CASCADE"), nullable=False, index=True)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    profile: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)


class Location(TimestampMixin, Base):
    __tablename__ = "locations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    current_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)


class LocationVersion(Base):
    __tablename__ = "location_versions"
    __table_args__ = (UniqueConstraint("location_id", "version_number", name="uq_location_version_number"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    location_id: Mapped[str] = mapped_column(ForeignKey("locations.id", ondelete="CASCADE"), nullable=False, index=True)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    profile: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)


class CreativeAssetAssignment(Base):
    __tablename__ = "creative_asset_assignments"
    __table_args__ = (UniqueConstraint("owner_type", "owner_version_id", "asset_version_id", "purpose", name="uq_creative_asset_assignment"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    owner_type: Mapped[str] = mapped_column(String(24), nullable=False)
    owner_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    owner_version_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    asset_id: Mapped[str] = mapped_column(ForeignKey("assets.id", ondelete="RESTRICT"), nullable=False, index=True)
    asset_version_id: Mapped[str] = mapped_column(ForeignKey("asset_versions.id", ondelete="RESTRICT"), nullable=False, index=True)
    purpose: Mapped[str] = mapped_column(String(40), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)


class CreativeDependency(Base):
    __tablename__ = "creative_dependencies"
    __table_args__ = (UniqueConstraint("source_type", "source_id", "target_type", "target_id", "relation", name="uq_creative_dependency"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    source_type: Mapped[str] = mapped_column(String(24), nullable=False)
    source_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    target_type: Mapped[str] = mapped_column(String(24), nullable=False)
    target_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    relation: Mapped[str] = mapped_column(String(80), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)


class Job(TimestampMixin, Base):
    __tablename__ = "jobs"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_jobs_idempotency_key"),
        UniqueConstraint("active_key", name="uq_jobs_active_key"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"), index=True)
    episode_id: Mapped[str | None] = mapped_column(ForeignKey("episodes.id", ondelete="SET NULL"), index=True)
    kind: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="queued", nullable=False, index=True)
    progress: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    input_data: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    output_data: Mapped[dict | None] = mapped_column(JSON)
    idempotency_key: Mapped[str] = mapped_column(String(128), default=new_id, nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), default=new_id, nullable=False)
    active_key: Mapped[str | None] = mapped_column(String(64), unique=True)
    worker_id: Mapped[str | None] = mapped_column(String(120))
    lease_token: Mapped[str | None] = mapped_column(String(36))
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempt_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    timeout_seconds: Mapped[int] = mapped_column(Integer, default=1800, nullable=False)
    retry_delay_seconds: Mapped[int] = mapped_column(Integer, default=10, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text)
    error_details: Mapped[dict | None] = mapped_column(JSON)
    events: Mapped[list["JobEvent"]] = relationship(back_populates="job", cascade="all, delete-orphan")


class JobEvent(Base):
    __tablename__ = "job_events"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    details: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)
    job: Mapped[Job] = relationship(back_populates="events")


class Approval(TimestampMixin, Base):
    __tablename__ = "approvals"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    episode_id: Mapped[str | None] = mapped_column(ForeignKey("episodes.id", ondelete="SET NULL"), index=True)
    job_id: Mapped[str | None] = mapped_column(ForeignKey("jobs.id", ondelete="SET NULL"), index=True)
    asset_version_id: Mapped[str | None] = mapped_column(ForeignKey("asset_versions.id", ondelete="RESTRICT"), index=True)
    story_version_id: Mapped[str | None] = mapped_column(ForeignKey("story_versions.id", ondelete="SET NULL"), index=True)
    character_version_id: Mapped[str | None] = mapped_column(ForeignKey("character_versions.id", ondelete="SET NULL"), index=True)
    location_version_id: Mapped[str | None] = mapped_column(ForeignKey("location_versions.id", ondelete="SET NULL"), index=True)
    costume_version_id: Mapped[str | None] = mapped_column(ForeignKey("costume_versions.id", ondelete="SET NULL"), index=True)
    storyboard_version_id: Mapped[str | None] = mapped_column(ForeignKey("storyboard_versions.id", ondelete="SET NULL"), index=True)
    artifact_type: Mapped[str] = mapped_column(String(60), nullable=False)
    artifact_version: Mapped[str] = mapped_column(String(80), nullable=False)
    decision: Mapped[str] = mapped_column(String(24), default="pending", nullable=False)
    feedback: Mapped[str | None] = mapped_column(Text)


class Storyboard(TimestampMixin, Base):
    __tablename__ = "storyboards"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    episode_id: Mapped[str] = mapped_column(ForeignKey("episodes.id", ondelete="CASCADE"), unique=True, nullable=False, index=True)
    current_version: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    source_story_version_id: Mapped[str | None] = mapped_column(ForeignKey("story_versions.id", ondelete="SET NULL"), index=True)
    scenes: Mapped[list["ProductionScene"]] = relationship(back_populates="storyboard", cascade="all, delete-orphan", order_by="ProductionScene.scene_order")


class StoryboardVersion(Base):
    __tablename__ = "storyboard_versions"
    __table_args__ = (UniqueConstraint("storyboard_id", "version_number", name="uq_storyboard_version_number"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    storyboard_id: Mapped[str] = mapped_column(ForeignKey("storyboards.id", ondelete="CASCADE"), nullable=False, index=True)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    source_story_version_id: Mapped[str | None] = mapped_column(ForeignKey("story_versions.id", ondelete="SET NULL"), index=True)
    snapshot: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)


class ProductionScene(TimestampMixin, Base):
    __tablename__ = "production_scenes"
    __table_args__ = (UniqueConstraint("storyboard_id", "scene_order", name="uq_scene_storyboard_order"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    storyboard_id: Mapped[str] = mapped_column(ForeignKey("storyboards.id", ondelete="CASCADE"), nullable=False, index=True)
    scene_order: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    location_id: Mapped[str | None] = mapped_column(ForeignKey("locations.id", ondelete="SET NULL"), index=True)
    location_name: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    time_of_day: Mapped[str] = mapped_column(String(80), default="", nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    duration_seconds: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    dialogue: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    narration: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    sound_requirements: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    storyboard: Mapped[Storyboard] = relationship(back_populates="scenes")
    shots: Mapped[list["StoryboardShot"]] = relationship(back_populates="scene", cascade="all, delete-orphan", order_by="StoryboardShot.shot_order")
    characters: Mapped[list["Character"]] = relationship(secondary="scene_characters")


class SceneCharacter(Base):
    __tablename__ = "scene_characters"
    __table_args__ = (UniqueConstraint("scene_id", "character_id", name="uq_scene_character"),)
    scene_id: Mapped[str] = mapped_column(ForeignKey("production_scenes.id", ondelete="CASCADE"), primary_key=True)
    character_id: Mapped[str] = mapped_column(ForeignKey("characters.id", ondelete="RESTRICT"), primary_key=True)


class StoryboardShot(TimestampMixin, Base):
    __tablename__ = "storyboard_shots"
    __table_args__ = (UniqueConstraint("scene_id", "shot_order", name="uq_shot_scene_order"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    scene_id: Mapped[str] = mapped_column(ForeignKey("production_scenes.id", ondelete="CASCADE"), nullable=False, index=True)
    shot_order: Mapped[int] = mapped_column(Integer, nullable=False)
    camera_angle: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    camera_movement: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    shot_size: Mapped[str] = mapped_column(String(80), default="", nullable=False)
    character_positions: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    action: Mapped[str] = mapped_column(Text, default="", nullable=False)
    expression: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    duration_seconds: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    storyboard_asset_version_id: Mapped[str | None] = mapped_column(ForeignKey("asset_versions.id", ondelete="SET NULL"), index=True)
    scene: Mapped[ProductionScene] = relationship(back_populates="shots")


class Asset(TimestampMixin, Base):
    __tablename__ = "assets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False, index=True)
    asset_type: Mapped[str] = mapped_column(String(32), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    relative_path: Mapped[str] = mapped_column(String(1024), nullable=False, unique=True)
    mime_type: Mapped[str] = mapped_column(String(160), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    current_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    is_approved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    project: Mapped[Project] = relationship(back_populates="assets")
    versions: Mapped[list["AssetVersion"]] = relationship(back_populates="asset", cascade="all, delete-orphan", order_by="AssetVersion.version_number")


class AssetVersion(Base):
    __tablename__ = "asset_versions"
    __table_args__ = (UniqueConstraint("asset_id", "version_number", name="uq_asset_version_number"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    asset_id: Mapped[str] = mapped_column(ForeignKey("assets.id", ondelete="CASCADE"), nullable=False, index=True)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    relative_path: Mapped[str] = mapped_column(String(1024), nullable=False, unique=True)
    mime_type: Mapped[str] = mapped_column(String(160), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)
    asset: Mapped[Asset] = relationship(back_populates="versions")


class AnimationScene(TimestampMixin, Base):
    __tablename__ = "animation_scenes"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    episode_id: Mapped[str | None] = mapped_column(ForeignKey("episodes.id", ondelete="SET NULL"), index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    character_asset_version_id: Mapped[str] = mapped_column(ForeignKey("asset_versions.id", ondelete="RESTRICT"), nullable=False, index=True)
    location_asset_version_id: Mapped[str] = mapped_column(ForeignKey("asset_versions.id", ondelete="RESTRICT"), nullable=False, index=True)
    current_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    scene_config: Mapped[dict] = mapped_column(JSON, nullable=False)


class AnimationSceneVersion(Base):
    __tablename__ = "animation_scene_versions"
    __table_args__ = (UniqueConstraint("scene_id", "version_number", name="uq_animation_scene_version_number"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    scene_id: Mapped[str] = mapped_column(ForeignKey("animation_scenes.id", ondelete="CASCADE"), nullable=False, index=True)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)


class VoiceProfile(TimestampMixin, Base):
    __tablename__ = "voice_profiles"
    __table_args__ = (UniqueConstraint("project_id", "name", name="uq_voice_profile_project_name"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    provider_key: Mapped[str] = mapped_column(String(40), default="piper", nullable=False)
    language: Mapped[str] = mapped_column(String(20), default="hi-IN", nullable=False)
    model_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    config_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    license_label: Mapped[str] = mapped_column(String(200), nullable=False)
    model_card_path: Mapped[str | None] = mapped_column(String(1024))
    license_reviewed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class AudioTake(Base):
    __tablename__ = "audio_takes"
    __table_args__ = (UniqueConstraint("line_id", "version_number", name="uq_audio_take_line_version"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    episode_id: Mapped[str | None] = mapped_column(ForeignKey("episodes.id", ondelete="SET NULL"), index=True)
    character_id: Mapped[str | None] = mapped_column(ForeignKey("characters.id", ondelete="SET NULL"), index=True)
    voice_profile_id: Mapped[str] = mapped_column(ForeignKey("voice_profiles.id", ondelete="RESTRICT"), nullable=False, index=True)
    asset_id: Mapped[str] = mapped_column(ForeignKey("assets.id", ondelete="RESTRICT"), nullable=False, index=True)
    asset_version_id: Mapped[str] = mapped_column(ForeignKey("asset_versions.id", ondelete="RESTRICT"), nullable=False, index=True)
    subtitle_asset_version_id: Mapped[str | None] = mapped_column(ForeignKey("asset_versions.id", ondelete="SET NULL"), index=True)
    job_id: Mapped[str | None] = mapped_column(ForeignKey("jobs.id", ondelete="SET NULL"), index=True)
    line_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    test_category: Mapped[str | None] = mapped_column(String(32))
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    source_text: Mapped[str] = mapped_column(Text, nullable=False)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    sample_rate: Mapped[int] = mapped_column(Integer, nullable=False)
    timings: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    provider_version: Mapped[str] = mapped_column(String(200), nullable=False)
    voice_license: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)


class Timeline(TimestampMixin, Base):
    __tablename__ = "timelines"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    episode_id: Mapped[str | None] = mapped_column(ForeignKey("episodes.id", ondelete="SET NULL"), index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, default=1, nullable=False)


class TimelineTrack(TimestampMixin, Base):
    __tablename__ = "timeline_tracks"
    __table_args__ = (UniqueConstraint("timeline_id", "track_order", name="uq_timeline_track_order"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    timeline_id: Mapped[str] = mapped_column(ForeignKey("timelines.id", ondelete="CASCADE"), nullable=False, index=True)
    track_order: Mapped[int] = mapped_column(Integer, nullable=False)
    track_type: Mapped[str] = mapped_column(String(24), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    volume: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    muted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class TimelineClip(TimestampMixin, Base):
    __tablename__ = "timeline_clips"
    __table_args__ = (
        UniqueConstraint("track_id", "clip_order", name="uq_timeline_clip_order"),
        CheckConstraint("((asset_version_id IS NOT NULL AND audio_take_id IS NULL) OR (asset_version_id IS NULL AND audio_take_id IS NOT NULL))", name="ck_timeline_clip_one_source"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    track_id: Mapped[str] = mapped_column(ForeignKey("timeline_tracks.id", ondelete="CASCADE"), nullable=False, index=True)
    clip_order: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    asset_version_id: Mapped[str | None] = mapped_column(ForeignKey("asset_versions.id", ondelete="RESTRICT"), index=True)
    audio_take_id: Mapped[str | None] = mapped_column(ForeignKey("audio_takes.id", ondelete="RESTRICT"), index=True)
    source_duration_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    source_in_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    start_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    volume: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)


class VideoExport(TimestampMixin, Base):
    __tablename__ = "video_exports"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    timeline_id: Mapped[str] = mapped_column(ForeignKey("timelines.id", ondelete="CASCADE"), nullable=False, index=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, unique=True, index=True)
    timeline_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    settings: Mapped[dict] = mapped_column(JSON, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="queued", nullable=False, index=True)
    progress: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    output_asset_id: Mapped[str | None] = mapped_column(ForeignKey("assets.id", ondelete="SET NULL"), index=True)
    output_asset_version_id: Mapped[str | None] = mapped_column(ForeignKey("asset_versions.id", ondelete="SET NULL"), index=True)
    subtitle_asset_id: Mapped[str | None] = mapped_column(ForeignKey("assets.id", ondelete="SET NULL"), index=True)
    subtitle_asset_version_id: Mapped[str | None] = mapped_column(ForeignKey("asset_versions.id", ondelete="SET NULL"), index=True)
    metadata_asset_id: Mapped[str | None] = mapped_column(ForeignKey("assets.id", ondelete="SET NULL"), index=True)
    metadata_asset_version_id: Mapped[str | None] = mapped_column(ForeignKey("asset_versions.id", ondelete="SET NULL"), index=True)
    metadata_json: Mapped[dict | None] = mapped_column(JSON)
    error_message: Mapped[str | None] = mapped_column(Text)
