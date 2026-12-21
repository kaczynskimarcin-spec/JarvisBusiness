import time
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

from app.schemas import MockInput


class RetryableProviderError(Exception):
    pass


@dataclass(frozen=True)
class ProviderResult:
    result: dict
    usage: dict
    cost: Decimal = Decimal("0")


class AIProvider(Protocol):
    def execute(
        self, payload: MockInput, *, attempt: int, idempotency_key: str
    ) -> ProviderResult: ...


class MockProvider:
    def execute(self, payload: MockInput, *, attempt: int, idempotency_key: str) -> ProviderResult:
        time.sleep(payload.delay_ms / 1000)
        if attempt <= payload.fail_until_attempt:
            raise RetryableProviderError("simulated_failure")
        return ProviderResult(
            result={"text": payload.text, "provider": "mock", "model": "mock-v1"},
            usage={"input_tokens": 0, "output_tokens": 0},
        )
