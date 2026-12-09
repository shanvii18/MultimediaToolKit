from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, computed_field

from app.core.security import sign_download_path


# ---------------- Project Schemas ----------------
class ProjectCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    description: str | None = None


class ProjectResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    owner_id: str | None = None
    title: str
    description: str | None = None
    created_at: datetime
    updated_at: datetime


# ---------------- Asset Schemas ----------------
class AssetResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    project_id: str | None = None
    owner_id: str | None = None
    filename: str
    media_type: str
    size: int
    checksum: str | None = None
    metadata_json: dict[str, Any] = {}
    created_at: datetime

    @computed_field  # type: ignore[prop-decorator]
    @property
    def download_url(self) -> str:
        """Short-lived signed path (relative to the API base) usable in <a>/<audio> tags."""
        return sign_download_path(self.id)


# ---------------- Job Schemas ----------------
class JobCreate(BaseModel):
    project_id: str | None = None
    tool: str = Field(..., description="Tool identifier, e.g. video_to_audio, speech_to_text, idea_to_storyboard")
    input_asset_ids: list[str] = Field(default_factory=list)
    params_json: dict[str, Any] = Field(default_factory=dict)


class JobOutputResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    job_id: str
    asset_id: str
    output_type: str
    created_at: datetime
    asset: AssetResponse | None = None


class JobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    project_id: str | None = None
    user_id: str | None = None
    tool: str
    status: str
    progress: int
    progress_message: str | None = None
    input_asset_ids: list[str] = []
    params_json: dict[str, Any] = {}
    error_code: str | None = None
    error_message: str | None = None
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
    cached_from: str | None = None  # set when the result was reused from an identical earlier job
    # While queued: how many jobs (anyone's) will be processed before this one. None once it has started.
    jobs_ahead: int | None = None
    outputs: list[JobOutputResponse] = []
