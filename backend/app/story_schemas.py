from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class StoryGenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=200)
    story_idea: str = Field(min_length=1, max_length=12000)
    genre: str = Field(min_length=1, max_length=80)
    language: str = Field(min_length=2, max_length=40)
    target_duration_minutes: int = Field(ge=1, le=240)
    audience: str = Field(min_length=1, max_length=200)
    tone: str = Field(min_length=1, max_length=200)
    creative_constraints: list[str] = Field(default_factory=list, max_length=50)
    character_requirements: list[str] = Field(default_factory=list, max_length=50)
    model: str = Field(min_length=1, max_length=200)
    episode_id: str | None = None
    timeout_seconds: int = Field(default=600, ge=10, le=3600)


class Character(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=120)
    role: str = Field(min_length=1, max_length=120)
    description: str = Field(min_length=1, max_length=3000)
    motivation: str = Field(min_length=1, max_length=2000)


class PlotBeat(BaseModel):
    model_config = ConfigDict(extra="forbid")
    act: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=200)
    summary: str = Field(min_length=1, max_length=4000)


class NarrationBlock(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=5000)
    purpose: str = Field(min_length=1, max_length=300)


class DialogueLine(BaseModel):
    model_config = ConfigDict(extra="forbid")
    character: str = Field(min_length=1, max_length=120)
    line: str = Field(min_length=1, max_length=3000)
    stage_direction: str | None = Field(default=None, max_length=1000)


class Scene(BaseModel):
    model_config = ConfigDict(extra="forbid")
    number: int = Field(ge=1, le=500)
    heading: str = Field(min_length=1, max_length=300)
    summary: str = Field(min_length=1, max_length=5000)
    narration_blocks: list[NarrationBlock] = Field(default_factory=list, max_length=100)
    dialogue: list[DialogueLine] = Field(default_factory=list, max_length=300)


class StoryContent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    concept: str = Field(min_length=1, max_length=5000)
    logline: str = Field(min_length=1, max_length=2000)
    synopsis: str = Field(min_length=1, max_length=10000)
    plot_structure: list[PlotBeat] = Field(min_length=3, max_length=30)
    characters: list[Character] = Field(min_length=1, max_length=50)
    conflict: str = Field(min_length=1, max_length=5000)
    twists: list[str] = Field(max_length=30)
    climax: str = Field(min_length=1, max_length=5000)
    ending: str = Field(min_length=1, max_length=5000)
    scenes: list[Scene] = Field(min_length=1, max_length=500)


class StoryEditRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    section: str = Field(min_length=1, max_length=40)
    value: Any


class StoryRegenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model: str = Field(min_length=1, max_length=200)
    timeout_seconds: int = Field(default=600, ge=10, le=3600)


class StoryVersionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    story_id: str
    version_number: int
    input_data: dict
    content: StoryContent
    provider_key: str
    provider_model: str
    created_at: datetime


class StoryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    project_id: str
    episode_id: str | None
    title: str
    current_version: int
    created_at: datetime
    updated_at: datetime


class StoryDetailRead(StoryRead):
    version: StoryVersionRead


class StoryApprovalRead(BaseModel):
    id: str
    decision: str
    story_version_id: str
    artifact_type: str
    artifact_version: str
    feedback: str | None
