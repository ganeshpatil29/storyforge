from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


TrackType = Literal["video", "dialogue", "narration", "music", "sound_effects", "subtitles"]


class TimelineCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=200)
    episode_id: str | None = Field(default=None, min_length=36, max_length=36)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Timeline name cannot be blank.")
        return value


class TimelineUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=200)
    episode_id: str | None = Field(default=None, min_length=36, max_length=36)
    expected_revision: int | None = Field(default=None, ge=1)


class TimelineTrackCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    track_type: TrackType
    name: str = Field(min_length=1, max_length=120)
    volume: float = Field(default=1.0, ge=0, le=1)
    muted: bool = False
    expected_revision: int | None = Field(default=None, ge=1)


class TimelineTrackUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=120)
    volume: float | None = Field(default=None, ge=0, le=1)
    muted: bool | None = None
    expected_revision: int | None = Field(default=None, ge=1)


class TrackOrderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    track_ids: list[str] = Field(min_length=1, max_length=64)
    expected_revision: int | None = Field(default=None, ge=1)


class TimelineClipCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    asset_version_id: str | None = Field(default=None, min_length=36, max_length=36)
    audio_take_id: str | None = Field(default=None, min_length=36, max_length=36)
    title: str | None = Field(default=None, max_length=200)
    start_ms: int = Field(default=0, ge=0, le=86_400_000)
    source_in_ms: int = Field(default=0, ge=0, le=86_400_000)
    duration_ms: int | None = Field(default=None, gt=0, le=86_400_000)
    volume: float = Field(default=1.0, ge=0, le=1)
    expected_revision: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def exactly_one_media_source(self):
        if (self.asset_version_id is None) == (self.audio_take_id is None):
            raise ValueError("Choose exactly one asset version or generated audio take.")
        return self


class TimelineClipUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    track_id: str | None = Field(default=None, min_length=36, max_length=36)
    title: str | None = Field(default=None, min_length=1, max_length=200)
    clip_order: int | None = Field(default=None, ge=0, le=9999)
    start_ms: int | None = Field(default=None, ge=0, le=86_400_000)
    source_in_ms: int | None = Field(default=None, ge=0, le=86_400_000)
    duration_ms: int | None = Field(default=None, gt=0, le=86_400_000)
    volume: float | None = Field(default=None, ge=0, le=1)
    expected_revision: int | None = Field(default=None, ge=1)


class ClipOrderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    clip_ids: list[str] = Field(min_length=1, max_length=500)
    expected_revision: int | None = Field(default=None, ge=1)


class TimelineClipRead(BaseModel):
    id: str
    track_id: str
    clip_order: int
    title: str
    asset_id: str
    asset_version_id: str
    audio_take_id: str | None
    source_duration_ms: int
    source_in_ms: int
    start_ms: int
    duration_ms: int
    end_ms: int
    volume: float
    media_status: Literal["available", "missing", "changed"]
    media_url: str
    mime_type: str


class TimelineTrackRead(BaseModel):
    id: str
    timeline_id: str
    track_order: int
    track_type: TrackType
    name: str
    volume: float
    muted: bool
    clips: list[TimelineClipRead]


class TimelineRead(BaseModel):
    id: str
    project_id: str
    episode_id: str | None
    name: str
    revision: int
    duration_ms: int
    created_at: datetime
    updated_at: datetime
    tracks: list[TimelineTrackRead]
