from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class VideoExportCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision: int = Field(ge=1)
    width: int = Field(default=1920, ge=128, le=1920)
    height: int = Field(default=1080, ge=72, le=1080)
    fps: Literal[24, 30] = 24
    video_bitrate_kbps: int = Field(default=8000, ge=500, le=40000)
    quality_crf: int = Field(default=23, ge=18, le=35)
    timeout_seconds: int = Field(default=3600, ge=30, le=21600)

    @model_validator(mode="after")
    def validate_frame_shape(self):
        if self.width * 9 != self.height * 16:
            raise ValueError("Export resolution must use a 16:9 aspect ratio.")
        if self.width % 2 or self.height % 2:
            raise ValueError("H.264 export dimensions must be even numbers.")
        return self


class VideoExportRead(BaseModel):
    id: str
    project_id: str
    timeline_id: str
    job_id: str
    timeline_revision: int
    settings: dict
    status: Literal["queued", "running", "completed", "failed", "cancelled", "interrupted"]
    progress: int
    output_asset_id: str | None
    output_asset_version_id: str | None
    subtitle_asset_id: str | None
    subtitle_asset_version_id: str | None
    metadata_asset_id: str | None
    metadata_asset_version_id: str | None
    metadata: dict | None
    error_message: str | None
    created_at: datetime
    updated_at: datetime
