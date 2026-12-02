from datetime import datetime
import json
from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from typing import Literal

T = TypeVar("T")


class ApiResponse(BaseModel, Generic[T]):
    data: T
    request_id: str | None = None


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: dict = Field(default_factory=dict)


class ErrorResponse(BaseModel):
    error: ErrorDetail
    request_id: str | None = None


class HealthData(BaseModel):
    status: str
    service: str
    api_version: str
    database: str


class SystemStatus(BaseModel):
    status: str
    database: str
    database_path: str
    database_bytes: int | None
    sqlite_version: str
    entities: list[str]
    storage_total_bytes: int | None = None
    storage_free_bytes: int | None = None


class ProjectCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=10000)
    language: str = Field(default="hi", min_length=2, max_length=20)
    genre: str = Field(default="drama", min_length=1, max_length=80)
    target_duration_minutes: int = Field(default=15, ge=1, le=240)
    creative_guidelines: str = Field(default="", max_length=10000)

    @field_validator("name", "language", "genre", mode="before")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        if isinstance(value, str):
            value = value.strip()
        return value


class ProjectUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = None
    language: str | None = Field(default=None, min_length=2, max_length=20)
    genre: str | None = Field(default=None, min_length=1, max_length=80)
    target_duration_minutes: int | None = Field(default=None, ge=1, le=240)
    creative_guidelines: str | None = Field(default=None, max_length=10000)

    @field_validator("name", "language", "genre", mode="before")
    @classmethod
    def strip_text(cls, value: str | None) -> str | None:
        return value.strip() if isinstance(value, str) else value

    @field_validator("name", "language", "genre", "target_duration_minutes", mode="before")
    @classmethod
    def required_project_fields_cannot_be_null(cls, value):
        if value is None:
            raise ValueError("This project field cannot be null.")
        return value


class ProjectStatusUpdate(BaseModel):
    status: Literal["active", "archived"]


class EpisodeCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    number: int = Field(ge=1, le=9999)
    title: str = Field(min_length=1, max_length=200)
    synopsis: str | None = Field(default=None, max_length=10000)
    target_duration_minutes: int | None = Field(default=None, ge=1, le=240)

    @field_validator("title", mode="before")
    @classmethod
    def strip_title(cls, value: str) -> str:
        return value.strip() if isinstance(value, str) else value


class EpisodeUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    number: int | None = Field(default=None, ge=1, le=9999)
    title: str | None = Field(default=None, min_length=1, max_length=200)
    synopsis: str | None = Field(default=None, max_length=10000)
    target_duration_minutes: int | None = Field(default=None, ge=1, le=240)
    status: Literal["draft", "planned", "in_production", "review", "completed", "on_hold"] | None = None

    @field_validator("title", mode="before")
    @classmethod
    def strip_title(cls, value: str | None) -> str | None:
        return value.strip() if isinstance(value, str) else value

    @field_validator("number", "title", "status", mode="before")
    @classmethod
    def required_episode_fields_cannot_be_null(cls, value):
        if value is None:
            raise ValueError("This episode field cannot be null.")
        return value


class ProjectRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    description: str | None
    status: str
    language: str
    genre: str
    target_duration_minutes: int
    creative_guidelines: str


class EpisodeRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    project_id: str
    number: int
    title: str
    status: str
    synopsis: str | None
    target_duration_minutes: int | None
    progress: int = 0


class JobRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    project_id: str | None
    episode_id: str | None
    kind: str
    status: str
    progress: int
    input_data: dict
    output_data: dict | None
    idempotency_key: str
    attempt_count: int
    max_attempts: int
    timeout_seconds: int
    retry_delay_seconds: int
    worker_id: str | None
    error_message: str | None
    error_details: dict | None
    available_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    created_at: datetime
    updated_at: datetime


class JobCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_id: str | None = None
    episode_id: str | None = None
    kind: str = Field(min_length=1, max_length=80)
    provider_key: str | None = Field(default=None, pattern="^(ollama|comfyui|piper|blender|ffmpeg)$")
    input_data: dict = Field(default_factory=dict)
    idempotency_key: str = Field(min_length=1, max_length=128)
    max_attempts: int = Field(default=3, ge=1, le=10)
    timeout_seconds: int = Field(default=1800, ge=1, le=604800)
    retry_delay_seconds: int = Field(default=10, ge=0, le=86400)

    @field_validator("kind", "idempotency_key", mode="before")
    @classmethod
    def strip_job_text(cls, value: str) -> str:
        return value.strip() if isinstance(value, str) else value

    @field_validator("input_data")
    @classmethod
    def limit_job_input_size(cls, value: dict) -> dict:
        if len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) > 1024 * 1024:
            raise ValueError("Job input metadata exceeds 1 MiB; keep large files on disk and pass asset IDs instead.")
        return value


class ProviderRead(BaseModel):
    key: str
    name: str
    category: str
    description: str
    enabled: bool
    status: str
    version: str | None
    last_seen_version: str | None
    last_checked_at: str | None
    capabilities: list[str]
    message: str
    base_url: str | None
    executable_path: str | None = None
    timeout_seconds: int
    models: list[str] = Field(default_factory=list)


class ProviderUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool
    base_url: str | None = Field(default=None, max_length=300)
    executable_path: str | None = Field(default=None, max_length=1024)
    timeout_seconds: int = Field(default=3, ge=1, le=20)


class JobClaimRequest(BaseModel):
    worker_id: str = Field(min_length=1, max_length=120)


class JobLeaseRequest(BaseModel):
    worker_id: str = Field(min_length=1, max_length=120)
    lease_token: str = Field(min_length=36, max_length=36)


class JobProgressRequest(JobLeaseRequest):
    progress: int = Field(ge=0, le=99)
    message: str | None = Field(default=None, max_length=2000)


class JobArtifactOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    asset_version_id: str = Field(min_length=36, max_length=36)
    artifact_type: str = Field(min_length=1, max_length=60)


class JobOutputPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    result: dict = Field(default_factory=dict)
    artifacts: list[JobArtifactOutput] = Field(default_factory=list, max_length=100)

    @field_validator("result")
    @classmethod
    def limit_job_output_size(cls, value: dict) -> dict:
        if len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) > 1024 * 1024:
            raise ValueError("Job output metadata exceeds 1 MiB; store media as assets and reference its version ID.")
        return value

    @field_validator("artifacts")
    @classmethod
    def reject_duplicate_artifacts(cls, value: list[JobArtifactOutput]) -> list[JobArtifactOutput]:
        identifiers = [(item.asset_version_id, item.artifact_type) for item in value]
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("Job output may not list the same artifact version more than once.")
        return value


class JobCompleteRequest(JobLeaseRequest):
    output_data: dict = Field(default_factory=dict)

    @field_validator("output_data")
    @classmethod
    def limit_job_output_body(cls, value: dict) -> dict:
        if len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) > 1024 * 1024:
            raise ValueError("Job output exceeds 1 MiB; store media as assets and reference its version ID.")
        return value


class JobFailureRequest(JobLeaseRequest):
    error_message: str = Field(min_length=1, max_length=10000)
    error_details: dict = Field(default_factory=dict)

    @field_validator("error_message", mode="before")
    @classmethod
    def strip_error_message(cls, value: str) -> str:
        return value.strip() if isinstance(value, str) else value

    @field_validator("error_details")
    @classmethod
    def limit_error_details(cls, value: dict) -> dict:
        if len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) > 65536:
            raise ValueError("Job error details may not exceed 64 KiB.")
        return value


class JobRetryRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=2000)


class JobClaimRead(JobRead):
    lease_token: str


class JobEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    job_id: str
    event_type: str
    message: str
    details: dict
    created_at: datetime


class ApprovalCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    asset_version_id: str | None = Field(default=None, min_length=36, max_length=36)
    story_version_id: str | None = Field(default=None, min_length=36, max_length=36)
    character_version_id: str | None = Field(default=None, min_length=36, max_length=36)
    location_version_id: str | None = Field(default=None, min_length=36, max_length=36)
    costume_version_id: str | None = Field(default=None, min_length=36, max_length=36)
    storyboard_version_id: str | None = Field(default=None, min_length=36, max_length=36)
    artifact_type: str = Field(min_length=1, max_length=60)
    episode_id: str | None = None
    job_id: str | None = None

    @model_validator(mode="after")
    def exactly_one_version(self):
        values = (self.asset_version_id, self.story_version_id, self.character_version_id, self.location_version_id, self.costume_version_id, self.storyboard_version_id)
        if sum(value is not None for value in values) != 1:
            raise ValueError("Provide exactly one asset_version_id or story_version_id.")
        return self


class ApprovalDecisionRequest(BaseModel):
    decision: Literal["approved", "rejected", "revision_requested"]
    feedback: str | None = Field(default=None, max_length=10000)


class ApprovalRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    project_id: str
    episode_id: str | None
    job_id: str | None
    asset_version_id: str | None
    story_version_id: str | None = None
    character_version_id: str | None = None
    location_version_id: str | None = None
    costume_version_id: str | None = None
    storyboard_version_id: str | None = None
    artifact_type: str
    artifact_version: str
    decision: str
    feedback: str | None
    created_at: datetime
    updated_at: datetime


class AssetRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    project_id: str
    asset_type: str
    original_filename: str
    mime_type: str
    size_bytes: int
    sha256: str
    current_version: int
    is_approved: bool
    created_at: datetime
    updated_at: datetime


class AssetVersionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    asset_id: str
    version_number: int
    original_filename: str
    mime_type: str
    size_bytes: int
    sha256: str
    created_at: datetime


class AssetIntegrityRead(BaseModel):
    asset_id: str
    valid: bool
    expected_sha256: str
    actual_sha256: str | None
    expected_size_bytes: int
    actual_size_bytes: int | None


class StorageStatus(BaseModel):
    data_root: str
    assets_root: str
    total_bytes: int
    free_bytes: int
    assets_total_bytes: int
    assets_free_bytes: int
    asset_count: int
    asset_bytes: int
    low_space: bool
    low_space_roots: list[str]
    warning_threshold_bytes: int


class BackupRead(BaseModel):
    filename: str
    size_bytes: int
    created_at: datetime


class RestoreRead(BaseModel):
    restored: bool
    restart_required: bool = True


class RestoreRequest(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
