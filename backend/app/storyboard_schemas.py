from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator


class SceneInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=200)
    location_id: str | None = None
    location_name: str = Field(default="", max_length=200)
    time_of_day: str = Field(default="", max_length=80)
    description: str = Field(default="", max_length=12000)
    character_ids: list[str] = Field(default_factory=list, max_length=100)
    duration_seconds: int = Field(default=0, ge=0, le=86400)
    dialogue: list[dict[str, Any]] = Field(default_factory=list, max_length=500)
    narration: list[dict[str, Any] | str] = Field(default_factory=list, max_length=200)
    sound_requirements: list[str] = Field(default_factory=list, max_length=100)


class SceneCreate(SceneInput):
    pass


class SceneUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(default=None, min_length=1, max_length=200)
    location_id: str | None = None
    location_name: str | None = Field(default=None, max_length=200)
    time_of_day: str | None = Field(default=None, max_length=80)
    description: str | None = Field(default=None, max_length=12000)
    character_ids: list[str] | None = Field(default=None, max_length=100)
    duration_seconds: int | None = Field(default=None, ge=0, le=86400)
    dialogue: list[dict[str, Any]] | None = Field(default=None, max_length=500)
    narration: list[dict[str, Any] | str] | None = Field(default=None, max_length=200)
    sound_requirements: list[str] | None = Field(default=None, max_length=100)

    @model_validator(mode="after")
    def reject_invalid_nulls(self):
        for field in self.model_fields_set:
            if field != "location_id" and getattr(self, field) is None:
                raise ValueError(f"{field} may not be null.")
        return self


class GenerateStoryboardRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    story_version_id: str = Field(min_length=36, max_length=36)


class ReorderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ordered_ids: list[str] = Field(min_length=1, max_length=500)


class ShotInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    camera_angle: str = Field(default="", max_length=120)
    camera_movement: str = Field(default="", max_length=120)
    shot_size: str = Field(default="", max_length=80)
    character_positions: list[dict[str, Any]] = Field(default_factory=list, max_length=100)
    action: str = Field(default="", max_length=8000)
    expression: str = Field(default="", max_length=300)
    duration_seconds: int = Field(default=0, ge=0, le=86400)
    storyboard_asset_version_id: str | None = None


class ShotCreate(ShotInput):
    pass


class ShotUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    camera_angle: str | None = Field(default=None, max_length=120)
    camera_movement: str | None = Field(default=None, max_length=120)
    shot_size: str | None = Field(default=None, max_length=80)
    character_positions: list[dict[str, Any]] | None = Field(default=None, max_length=100)
    action: str | None = Field(default=None, max_length=8000)
    expression: str | None = Field(default=None, max_length=300)
    duration_seconds: int | None = Field(default=None, ge=0, le=86400)
    storyboard_asset_version_id: str | None = None

    @model_validator(mode="after")
    def reject_invalid_nulls(self):
        for field in self.model_fields_set:
            if field != "storyboard_asset_version_id" and getattr(self, field) is None:
                raise ValueError(f"{field} may not be null.")
        return self


class ShotRead(BaseModel):
    id: str
    shot_order: int
    camera_angle: str
    camera_movement: str
    shot_size: str
    character_positions: list[dict[str, Any]]
    action: str
    expression: str
    duration_seconds: int
    storyboard_asset_version_id: str | None


class SceneRead(BaseModel):
    id: str
    scene_order: int
    title: str
    location_id: str | None
    location_name: str
    time_of_day: str
    description: str
    character_ids: list[str]
    duration_seconds: int
    dialogue: list[dict[str, Any]]
    narration: list[Any]
    sound_requirements: list[str]
    shots: list[ShotRead]


class StoryboardRead(BaseModel):
    id: str
    episode_id: str
    project_id: str
    current_version: int
    source_story_version_id: str | None
    source_story_version_number: int | None
    stale: bool
    scenes: list[SceneRead]
    updated_at: datetime


class StoryboardVersionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    storyboard_id: str
    version_number: int
    source_story_version_id: str | None
    snapshot: dict[str, Any]
    created_at: datetime
