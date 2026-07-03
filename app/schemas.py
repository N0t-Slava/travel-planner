from __future__ import annotations

from datetime import date, datetime
from math import ceil
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.enums import ProjectStatus


class ProjectPlaceCreate(BaseModel):
    external_id: str = Field(..., min_length=1, max_length=64, examples=["129884"])
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("external_id", mode="before")
    @classmethod
    def coerce_external_id(cls, value: Any) -> str:
        if value is None:
            raise ValueError("external_id is required")
        cleaned = str(value).strip()
        if not cleaned:
            raise ValueError("external_id must not be blank")
        return cleaned


class ProjectCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120, examples=["Chicago art weekend"])
    description: str | None = Field(default=None, max_length=2000)
    start_date: date | None = None
    places: list[ProjectPlaceCreate] = Field(default_factory=list, max_length=10)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("name must not be blank")
        return cleaned

    @model_validator(mode="after")
    def validate_unique_places(self) -> "ProjectCreate":
        external_ids = [place.external_id for place in self.places]
        if len(external_ids) != len(set(external_ids)):
            raise ValueError("places must not contain duplicate external_id values")
        return self


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    start_date: date | None = None

    @field_validator("name")
    @classmethod
    def strip_optional_name(cls, value: str | None) -> str | None:
        if value is None:
            return value
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("name must not be blank")
        return cleaned

    @model_validator(mode="after")
    def require_a_field(self) -> "ProjectUpdate":
        if not self.model_fields_set:
            raise ValueError("at least one project field must be provided")
        return self


class ProjectPlaceUpdate(BaseModel):
    notes: str | None = Field(default=None, max_length=2000)
    visited: bool | None = None

    @model_validator(mode="after")
    def require_a_field(self) -> "ProjectPlaceUpdate":
        if not self.model_fields_set:
            raise ValueError("at least one place field must be provided")
        return self


class ProjectPlaceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    external_id: str
    external_title: str
    external_artist_title: str | None
    external_image_id: str | None
    external_image_url: str | None
    external_api_url: str
    notes: str | None
    visited: bool
    visited_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ProjectRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str | None
    start_date: date | None
    status: ProjectStatus
    created_at: datetime
    updated_at: datetime
    places: list[ProjectPlaceRead] = Field(default_factory=list)


class Pagination(BaseModel):
    total: int
    page: int
    size: int
    pages: int

    @classmethod
    def from_total(cls, total: int, page: int, size: int) -> "Pagination":
        return cls(total=total, page=page, size=size, pages=ceil(total / size) if total else 0)


class ProjectListResponse(Pagination):
    items: list[ProjectRead]


class ProjectPlaceListResponse(Pagination):
    items: list[ProjectPlaceRead]


class ExternalPlaceRead(BaseModel):
    external_id: str
    title: str
    artist_title: str | None
    image_id: str | None
    image_url: str | None
    api_url: str


class ExternalPlaceSearchResponse(Pagination):
    items: list[ExternalPlaceRead]
