"""Common API response schemas."""

from typing import Literal

from pydantic import BaseModel, ConfigDict


class DatabaseHealth(BaseModel):
    connected: bool
    detail: str | None = None


class HealthResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    status: Literal["ok", "degraded"]
    app_name: str
    version: str
    environment: str
    database: DatabaseHealth
