from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class CharacterProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: str = Field(default="", max_length=160)
    description: str = Field(default="", max_length=10000)
    appearance: str = Field(default="", max_length=10000)
    clothing: str = Field(default="", max_length=10000)
    personality: str = Field(default="", max_length=10000)
    age_range: str = Field(default="", max_length=80)
    voice_assignment: str = Field(default="", max_length=500)
    rig_information: str = Field(default="", max_length=10000)
    continuity_notes: str = Field(default="", max_length=10000)


class CharacterCreate(CharacterProfile):
    name: str = Field(min_length=1, max_length=160)


class CharacterUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=160)
    role: str | None = Field(default=None, max_length=160)
    description: str | None = Field(default=None, max_length=10000)
    appearance: str | None = Field(default=None, max_length=10000)
    clothing: str | None = Field(default=None, max_length=10000)
    personality: str | None = Field(default=None, max_length=10000)
    age_range: str | None = Field(default=None, max_length=80)
    voice_assignment: str | None = Field(default=None, max_length=500)
    rig_information: str | None = Field(default=None, max_length=10000)
    continuity_notes: str | None = Field(default=None, max_length=10000)

    @model_validator(mode="after")
    def reject_null_edits(self):
        if any(getattr(self, field) is None for field in self.model_fields_set):
            raise ValueError("Character fields may not be set to null.")
        return self


class LocationProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    description: str = Field(default="", max_length=10000)
    environment_type: str = Field(default="", max_length=160)
    lighting: str = Field(default="", max_length=5000)
    props: list[str] = Field(default_factory=list, max_length=200)
    continuity_notes: str = Field(default="", max_length=10000)


class LocationCreate(LocationProfile):
    name: str = Field(min_length=1, max_length=160)


class LocationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=10000)
    environment_type: str | None = Field(default=None, max_length=160)
    lighting: str | None = Field(default=None, max_length=5000)
    props: list[str] | None = Field(default=None, max_length=200)
    continuity_notes: str | None = Field(default=None, max_length=10000)

    @model_validator(mode="after")
    def reject_null_edits(self):
        if any(getattr(self, field) is None for field in self.model_fields_set):
            raise ValueError("Location fields may not be set to null.")
        return self


class CostumeProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    description: str = Field(default="", max_length=10000)
    clothing: str = Field(default="", max_length=10000)
    appearance: str = Field(default="", max_length=10000)
    color_palette: str = Field(default="", max_length=1000)
    continuity_notes: str = Field(default="", max_length=10000)


class CostumeCreate(CostumeProfile):
    name: str = Field(min_length=1, max_length=160)


class CostumeUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=10000)
    clothing: str | None = Field(default=None, max_length=10000)
    appearance: str | None = Field(default=None, max_length=10000)
    color_palette: str | None = Field(default=None, max_length=1000)
    continuity_notes: str | None = Field(default=None, max_length=10000)

    @model_validator(mode="after")
    def reject_null_edits(self):
        if any(getattr(self, field) is None for field in self.model_fields_set):
            raise ValueError("Costume fields may not be set to null.")
        return self


class CharacterVersionRead(BaseModel):
    id: str
    character_id: str
    version_number: int
    profile: CharacterProfile
    created_at: datetime


class CostumeVersionRead(BaseModel):
    id: str
    costume_id: str
    version_number: int
    profile: CostumeProfile
    created_at: datetime


class LocationVersionRead(BaseModel):
    id: str
    location_id: str
    version_number: int
    profile: LocationProfile
    created_at: datetime


class AssetAssignmentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    owner_type: Literal["character", "costume", "location"]
    owner_id: str = Field(min_length=36, max_length=36)
    owner_version_id: str = Field(min_length=36, max_length=36)
    asset_version_id: str = Field(min_length=36, max_length=36)
    purpose: Literal["reference_image", "model_reference", "blender_asset", "rig_reference", "prop_reference", "other"]


class CreativeAssetAssignmentRead(BaseModel):
    id: str
    owner_type: str
    owner_id: str
    owner_version_id: str
    asset_id: str
    asset_version_id: str
    asset_type: str
    original_filename: str
    mime_type: str
    current_asset_version: int
    assigned_asset_version: int
    purpose: str
    download_url: str


class CreativeDependencyCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_type: Literal["character", "costume", "location"]
    source_id: str = Field(min_length=36, max_length=36)
    target_type: Literal["character", "costume", "location"]
    target_id: str = Field(min_length=36, max_length=36)
    relation: str = Field(min_length=1, max_length=80)


class CreativeDependencyRead(BaseModel):
    id: str
    project_id: str
    source_type: str
    source_id: str
    target_type: str
    target_id: str
    relation: str
    target_name: str
    created_at: datetime


class CostumeRead(BaseModel):
    id: str
    character_id: str
    name: str
    current_version: int
    version: CostumeVersionRead
    history: list[CostumeVersionRead]
    assets: list[CreativeAssetAssignmentRead]


class CharacterRead(BaseModel):
    id: str
    project_id: str
    name: str
    current_version: int
    version: CharacterVersionRead
    history: list[CharacterVersionRead]
    costumes: list[CostumeRead]
    assets: list[CreativeAssetAssignmentRead]
    dependencies: list[CreativeDependencyRead]
    created_at: datetime
    updated_at: datetime


class LocationRead(BaseModel):
    id: str
    project_id: str
    name: str
    current_version: int
    version: LocationVersionRead
    history: list[LocationVersionRead]
    assets: list[CreativeAssetAssignmentRead]
    dependencies: list[CreativeDependencyRead]
    created_at: datetime
    updated_at: datetime
