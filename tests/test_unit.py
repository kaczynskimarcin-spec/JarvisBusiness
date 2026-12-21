import json
import logging
import uuid
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import Settings
from app.logging_config import JsonFormatter
from app.main import create_app
from app.providers import MockProvider, RetryableProviderError
from app.queue import Claim
from app.schemas import JobCreate, MockInput
from app.worker import execute_claim


def test_mock_provider_is_free():
    result = MockProvider().execute(MockInput(text="hello"), attempt=1, idempotency_key="unit-key")
    assert result.result["text"] == "hello"
    assert result.cost == Decimal("0")
    assert result.usage == {"input_tokens": 0, "output_tokens": 0}


def test_mock_failure_is_explicit():
    with pytest.raises(RetryableProviderError):
        MockProvider().execute(
            MockInput(text="retry", fail_until_attempt=1), attempt=1, idempotency_key="unit-key"
        )


@pytest.mark.parametrize(
    "override",
    [
        {"mode": "LIVE"},
        {"provider": "openai"},
        {"model": "paid-model"},
        {"api_budget": "1"},
        {"api_budget": "-1"},
        {"database_url": "sqlite:///local.db"},
        {"api_token": "short"},
    ],
)
def test_config_fails_closed(override):
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            **{
                "database_url": "postgresql+psycopg://user@localhost/jarvis",
                "api_token": "test-" + "x" * 32,
                **override,
            },
        )


@pytest.mark.parametrize(
    "data",
    [
        {"kind": "publish"},
        {"max_attempts": 0},
        {"max_attempts": 11},
        {"timeout_seconds": 0},
        {"timeout_seconds": float("inf")},
        {"payload": {"text": "x", "delay_ms": -1}},
        {"payload": {"text": "x", "api_key": "secret"}},
    ],
)
def test_job_input_is_bounded(data):
    with pytest.raises(ValidationError):
        JobCreate.model_validate({"payload": {"text": "test"}, **data})


def test_health_auth_and_validation_without_db(settings):
    with TestClient(create_app(settings)) as client:
        assert client.get("/health/live").json()["mode"] == "MOCK"
        assert client.get("/health/ready").status_code == 503
        assert client.get(f"/v1/jobs/{uuid.uuid4()}").status_code == 401
        assert client.post("/v1/jobs", json={"payload": {"text": "hello"}}).status_code == 401
        response = client.post(
            "/v1/jobs",
            json={"payload": {"text": "hi", "secret": "hidden"}},
            headers={
                "Authorization": f"Bearer {settings.api_token.get_secret_value()}",
                "Idempotency-Key": "unit-validation",
            },
        )
        assert response.status_code == 422
        assert "hidden" not in response.text


def test_logs_do_not_include_payloads():
    record = logging.LogRecord("jarvis", logging.ERROR, "", 1, "password=secret", (), None)
    record.event = "test.event"
    assert "secret" not in JsonFormatter().format(record)
    assert json.loads(JsonFormatter().format(record))["event"] == "test.event"


def test_process_timeout_terminates_child():
    claim = Claim(uuid.uuid4(), uuid.uuid4(), 1, {"text": "x", "delay_ms": 60000}, 0.3, "key")
    assert execute_claim(claim)["error_code"] == "timeout"


def test_process_success():
    claim = Claim(uuid.uuid4(), uuid.uuid4(), 1, {"text": "subprocess"}, 15, "key")
    assert execute_claim(claim)["result"]["text"] == "subprocess"
