from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Coordinate = Annotated[float, Field(ge=-1000, le=1000)]
Angle = Annotated[float, Field(ge=-36000, le=36000)]


class AnimationSceneWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=200)
    episode_id: str | None = Field(default=None, min_length=36, max_length=36)
    character_asset_version_id: str = Field(min_length=36, max_length=36)
    location_asset_version_id: str = Field(min_length=36, max_length=36)
    action: Literal["idle", "walk", "run", "gesture"] = "idle"
    duration_seconds: int = Field(default=4, ge=1, le=12)
    fps: Literal[24, 30] = 24
    position: tuple[Coordinate, Coordinate, Coordinate] = (0.0, 0.0, 0.0)
    rotation_degrees: tuple[Angle, Angle, Angle] = (0.0, 0.0, 0.0)
    camera_motion: Literal["static", "dolly_in", "pan", "orbit"] = "static"
    expression: Literal["neutral", "smile", "sad", "angry", "surprised"] = "neutral"
    width: int = Field(default=640, ge=128, le=960)
    height: int = Field(default=360, ge=128, le=960)
    timeout_seconds: int = Field(default=300, ge=30, le=900)

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Scene title cannot be blank.")
        return cleaned


class AnimationSceneRead(BaseModel):
    id: str
    project_id: str
    episode_id: str | None
    title: str
    character_asset_version_id: str
    location_asset_version_id: str
    current_version: int
    config: dict
    created_at: str
    updated_at: str


class AnimationSceneVersionRead(BaseModel):
    id: str
    scene_id: str
    version_number: int
    snapshot: dict
    created_at: str


class AnimationRenderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    timeout_seconds: int | None = Field(default=None, ge=30, le=900)
