from typing import Any

from pydantic import BaseModel, ConfigDict, HttpUrl


class SourceOptions(BaseModel):
    model_config = ConfigDict(extra="allow")
    steps: list[dict[str, Any]] = []
    listing: dict[str, Any] | None = None
    detail: dict[str, Any] | None = None
    pagination: dict[str, Any] | None = None
    headed: bool = False


class JobData(BaseModel):
    url: HttpUrl
    title: str
    body: str | None = None
    body_html: str | None = None
    location: str | None = None
    detail_complete: bool | None = None
