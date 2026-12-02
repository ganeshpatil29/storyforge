from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class VoiceProfileCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=160)
    language: str = Field(default="hi-IN", pattern="^hi[-_]IN$")
    model_path: str = Field(min_length=1, max_length=1024)
    config_path: str = Field(min_length=1, max_length=1024)
    license_label: str = Field(min_length=1, max_length=200)
    model_card_path: str | None = Field(default=None, max_length=1024)
    license_reviewed: bool = False

    @field_validator("name", "language", "license_label", mode="before")
    @classmethod
    def strip_strings(cls, value):
        return value.strip() if isinstance(value, str) else value


class VoiceProfileRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    project_id: str
    name: str
    provider_key: str
    language: str
    model_path: str
    config_path: str
    license_label: str
    model_card_path: str | None
    license_reviewed: bool
    available: bool
    created_at: datetime
    updated_at: datetime


class CharacterVoiceAssignment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    voice_profile_id: str = Field(min_length=36, max_length=36)


class AudioGenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=5000)
    title: str = Field(default="Audio preview", min_length=1, max_length=200)
    kind: Literal["pronunciation", "narration", "dialogue"] = "pronunciation"
    test_category: Literal["pronunciation", "voice_differentiation", "dialogue_timing", "audio_quality"] | None = None
    voice_profile_id: str = Field(min_length=36, max_length=36)
    episode_id: str | None = Field(default=None, min_length=36, max_length=36)
    character_id: str | None = Field(default=None, min_length=36, max_length=36)
    line_id: str | None = Field(default=None, min_length=36, max_length=36)
    create_subtitles: bool = True
    timeout_seconds: int = Field(default=180, ge=1, le=600)

    @field_validator("text", "title", mode="before")
    @classmethod
    def strip_text(cls, value):
        return value.strip() if isinstance(value, str) else value


class AudioTakeRead(BaseModel):
    id: str
    project_id: str
    episode_id: str | None
    character_id: str | None
    voice_profile_id: str
    asset_id: str
    asset_version_id: str
    subtitle_asset_version_id: str | None
    job_id: str | None
    line_id: str
    version_number: int
    kind: str
    test_category: str | None
    title: str
    source_text: str
    duration_ms: int
    sample_rate: int
    timings: dict
    provider_version: str
    voice_license: str
    created_at: datetime
    audio_url: str
    subtitle_url: str | None


class AudioGenerationRead(BaseModel):
    job_id: str
    job_status: str
    take: AudioTakeRead | None
    error_message: str | None = None
