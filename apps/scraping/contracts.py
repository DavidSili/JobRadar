from typing import Any

from pydantic import BaseModel, ConfigDict, HttpUrl


class SourceOptions(BaseModel):
    model_config = ConfigDict(extra="allow")
    steps: list[dict[str, Any]] = []
    listing: dict[str, Any] | None = None
    detail: dict[str, Any] | None = None
    pagination: dict[str, Any] | None = None
    headed: bool = False
    fetch_job_metadata: bool = True


class JobData(BaseModel):
    url: HttpUrl
    title: str
    body: str | None = None
    body_html: str | None = None
    location: str | None = None
    shift: str | None = None
    employment_type: str | None = None
    work_mode: str | None = None
    flexible_hours: str | None = None
    metadata_checked: bool | None = None
    detail_complete: bool | None = None
