import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class MockInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(max_length=4096)
    delay_ms: int = Field(default=0, ge=0, le=60000)
    fail_until_attempt: int = Field(default=0, ge=0, le=10)


class JobCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["mock.echo"] = "mock.echo"
    payload: MockInput
    max_attempts: int = Field(default=3, ge=1, le=10)
    timeout_seconds: float = Field(default=30, ge=0.2, le=300, allow_inf_nan=False)


class JobView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    kind: str
    status: str
    attempts: int
    max_attempts: int
    timeout_seconds: float
    result: dict | None
    error_code: str | None
    created_at: datetime
    updated_at: datetime


class RunView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    attempt: int
    worker_id: str
    status: str
    provider: str
    model: str
    instruction_version: str
    error_code: str | None
    started_at: datetime
    finished_at: datetime | None
