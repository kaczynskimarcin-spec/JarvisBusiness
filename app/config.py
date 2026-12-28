from decimal import Decimal
from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", extra="ignore", env_prefix="JARVIS_", hide_input_in_errors=True
    )

    database_url: SecretStr
    api_token: SecretStr = Field(min_length=32)
    mode: Literal["MOCK", "APPROVAL_REQUIRED", "LIVE"] = "MOCK"
    provider: Literal["mock"] = "mock"
    model: Literal["mock-v1"] = "mock-v1"
    api_budget: Decimal = Decimal("0")
    owner_token: SecretStr | None = Field(default=None, min_length=32)
    paid_calls_enabled: bool = False
    openai_api_key: SecretStr | None = None
    usd_pln_rate: Decimal = Field(default=Decimal("0"), ge=0, allow_inf_nan=False)
    fx_valid_until: str = ""
    pilot_limit_pln: Literal[500] = 500
    # Shown to Wikimedia as the operator of this client; without it no photographs are searched.
    public_contact: str = Field(default="", max_length=200, pattern=r"^[\x21-\x27\x2a-\x7e]*$")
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
        if not value.is_finite() or value < 0:
            raise ValueError("Budget must be finite and nonnegative")
        return value

    @model_validator(mode="after")
    def safe_mode(self):
        if self.mode == "MOCK" and (self.api_budget != 0 or self.paid_calls_enabled):
            raise ValueError("MOCK requires zero paid budget and disabled paid calls")
        if self.mode == "LIVE" and not (
            self.paid_calls_enabled and self.openai_api_key and self.api_budget > 0
        ):
            raise ValueError("LIVE requires an explicit paid switch, key and budget")
        if self.owner_token and self.owner_token == self.api_token:
            raise ValueError("Owner and caller tokens must differ")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
