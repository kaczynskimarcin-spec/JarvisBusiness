from decimal import Decimal
from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", extra="ignore", env_prefix="JARVIS_", hide_input_in_errors=True
    )

    database_url: SecretStr
    api_token: SecretStr = Field(min_length=32)
    mode: Literal["MOCK"] = "MOCK"
    provider: Literal["mock"] = "mock"
    model: Literal["mock-v1"] = "mock-v1"
    api_budget: Decimal = Decimal("0")
    poll_seconds: float = Field(default=1, ge=0.05, le=30)
    lease_grace_seconds: int = Field(default=10, ge=2, le=60)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    @field_validator("database_url")
    @classmethod
    def postgres_only(cls, value: SecretStr) -> SecretStr:
        if make_url(value.get_secret_value()).drivername != "postgresql+psycopg":
            raise ValueError("PostgreSQL with psycopg is required")
        return value

    @field_validator("api_budget")
    @classmethod
    def zero_budget(cls, value: Decimal) -> Decimal:
        if value != 0:
            raise ValueError("Stage one permits only a zero API budget")
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
