from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class BlenderAssetImport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    asset_version_id: str = Field(min_length=36, max_length=36)
    role: Literal["character", "location", "prop"]
    display_name: str = Field(min_length=1, max_length=120)


class BlenderTestSceneRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    template: Literal["test_scene", "studio_stage"] = "test_scene"
    width: int = Field(default=640, ge=64, le=1280)
    height: int = Field(default=360, ge=64, le=1280)
    asset_imports: list[BlenderAssetImport] = Field(default_factory=list, max_length=20)
    timeout_seconds: int = Field(default=180, ge=10, le=600)
