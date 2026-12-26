import json

import httpx2
import pytest

from app.mock_agents import execute
from app.openai_provider import OpenAIProvider, strict_schema
from app.role_contracts import CONTRACTS
from app.tools import build_product, calculate_finance, performance_metrics


def test_finance_exact_and_missing():
    values = dict(
        price="50",
        fee_fraction="0.1",
        fixed_fee="1",
        variable_cost="2",
        marketing_per_unit="3",
        refund_fraction="0.02",
        tax_per_unit="0",
        fixed_cost="100",
        hours="2",
        hourly_rate="25",
        currency="PLN",
    )
    result = calculate_finance(values)
    assert result["unit_margin"] == "38.00"
    assert result["break_even_units"] == 4
    assert calculate_finance({})["unit_margin"] is None
    values["price"] = "0"
    assert calculate_finance(values)["break_even_units"] is None


def test_performance_is_not_simulated_sales():
    assert performance_metrics([])["status"] == "no_data"
    assert (
        performance_metrics(
            [{"views": 100, "sales": 5, "revenue": 100, "cost": 20, "refunds": 10}]
        )["profit"]
        == "70"
    )


@pytest.mark.parametrize("role", list(CONTRACTS))
def test_each_role_has_valid_explicit_mock_contract(role):
    outcome = execute(
        {"role": role}, json.dumps({"niches": ["test"], "artifact_qa": {"passed": True}})
    )
    assert outcome["simulation"] is True
    assert outcome["billing"] == "known"
    CONTRACTS[role].model_validate(outcome["result"])


def test_product_is_real_escaped_file():
    result = execute({"role": "product_creator"}, "{}")["result"]
    result["title"] = "<script>alert('x')</script>"
    content, qa = build_product(result)
    assert qa["passed"]
    assert "<script>" not in content
    assert "&lt;script&gt;" in content


def response_body(result):
    return {
        "id": "resp-test",
        "object": "response",
        "created_at": 1,
        "status": "completed",
        "model": "configurable-model",
        "output": [
            {
                "id": "msg-test",
                "type": "message",
                "role": "assistant",
                "status": "completed",
                "content": [{"type": "output_text", "text": json.dumps(result), "annotations": []}],
            }
        ],
        "usage": {
            "input_tokens": 10,
            "output_tokens": 20,
            "total_tokens": 30,
            "input_tokens_details": {"cached_tokens": 2},
            "output_tokens_details": {"reasoning_tokens": 3},
        },
    }


def snapshot():
    return {
        "role": "infra",
        "instructions": "Return the schema.",
        "route": {"model": "configurable-model", "max_output_tokens": 64},
    }


def test_official_sdk_structured_response_without_network():
    requests = []

    def handle(request):
        requests.append(json.loads(request.content))
        return httpx2.Response(
            200, json=response_body({"result": "ok", "assumptions": [], "uncertainties": []})
        )

    with httpx2.Client(transport=httpx2.MockTransport(handle)) as client:
        provider = OpenAIProvider(api_key="fake-test-key", authorized=True, http_client=client)
        outcome = provider.execute(snapshot(), "test", "request-id")
    assert outcome["status"] == "succeeded"
    assert outcome["usage"]["cached_input_tokens"] == 2
    assert requests[0]["store"] is False
    assert requests[0]["text"]["format"]["strict"] is True
    assert requests[0]["model"] == "configurable-model"


@pytest.mark.parametrize(
    "status,retry,billing",
    [
        (400, False, "not_sent"),
        (401, False, "not_sent"),
        (403, False, "not_sent"),
        (404, False, "not_sent"),
        (429, True, "not_sent"),
        (500, False, "unknown"),
    ],
)
def test_sdk_errors_fail_closed(status, retry, billing):
    count = 0

    def handle(request):
        nonlocal count
        count += 1
        return httpx2.Response(
            status,
            json={"error": {"message": "secret payload must not leak", "type": "rate_limit_error"}},
        )

    with httpx2.Client(transport=httpx2.MockTransport(handle)) as client:
        provider = OpenAIProvider(api_key="fake", authorized=True, http_client=client)
        outcome = provider.execute(snapshot(), "test", "id")
    assert count == 1  # SDK retries are disabled.
    assert outcome["retryable"] is retry and outcome["billing"] == billing
    assert "secret" not in json.dumps(outcome)


def test_sdk_invalid_output_preserves_usage():
    with httpx2.Client(
        transport=httpx2.MockTransport(
            lambda r: httpx2.Response(200, json=response_body({"wrong": "shape"}))
        )
    ) as client:
        outcome = OpenAIProvider(api_key="fake", authorized=True, http_client=client).execute(
            snapshot(), "x", "id"
        )
    assert outcome["error_code"] == "invalid_structured_output"
    assert outcome["billing"] == "known"
    assert outcome["provider_diagnostics"]["validation_stage"] == "contract"
    assert outcome["provider_diagnostics"]["validation_errors"]


@pytest.mark.parametrize("failure", ["enum", "business_rule", "invalid_json"])
def test_reviewer_diagnostics_fail_closed_without_retry_or_content(failure):
    result = {
        "recommendation": "research_more",
        "reasons": ["private-result-marker"],
        "evidence_ids": [],
        "confidence": "low",
        "blockers": [],
        "collaboration": None,
    }
    if failure == "enum":
        result["recommendation"] = "private-enum-marker"
    if failure == "business_rule":
        result["collaboration"] = {
            "complete": True,
            "messages": [],
            "tasks": [
                {
                    "key": "analysis",
                    "agent_id": "market-research",
                    "kind": "research",
                    "goal": "private-task-marker",
                    "depends_on": [],
                    "acceptance_criteria": [],
                    "complexity": 1,
                    "required_competencies": [],
                    "tool_choices": None,
                    "generation": None,
                }
            ],
        }
    body = response_body(result)
    if failure == "invalid_json":
        body["output"][0]["content"][0]["text"] = "private-json-marker"
    calls = []

    def handle(request):
        calls.append(request)
        return httpx2.Response(200, json=body)

    with httpx2.Client(transport=httpx2.MockTransport(handle)) as client:
        state = snapshot()
        state["role"] = "independent_reviewer"
        outcome = OpenAIProvider(api_key="fake", authorized=True, http_client=client).execute(
            state, "private-input-marker", "id"
        )
    assert len(calls) == 1
    assert outcome["error_code"] == "invalid_structured_output"
    assert outcome["retryable"] is False
    assert outcome["billing"] == "known"
    assert outcome["usage"]["output_tokens"] == 20
    assert outcome["response_id"] == "resp-test"
    assert "private-" not in json.dumps(outcome)
    assert "result" not in outcome


def test_provider_incomplete_diagnostics_preserve_usage_and_reason():
    body = response_body({})
    body.update(status="incomplete", incomplete_details={"reason": "max_output_tokens"})
    with httpx2.Client(
        transport=httpx2.MockTransport(lambda r: httpx2.Response(200, json=body))
    ) as client:
        outcome = OpenAIProvider(api_key="fake", authorized=True, http_client=client).execute(
            snapshot(), "x", "id"
        )
    assert outcome["error_code"] == "openai_incomplete"
    assert outcome["provider_diagnostics"]["incomplete_reason"] == "max_output_tokens"
    assert outcome["billing"] == "known"
    assert outcome["retryable"] is False


def test_validation_diagnostics_survive_settlement_without_changing_charge(monkeypatch):
    from decimal import Decimal
    from types import SimpleNamespace

    from app import execution
    from app.models import CostEntry

    added = []
    charges = []
    reservation = SimpleNamespace(call_started=True)
    session = SimpleNamespace(get=lambda *args: reservation, add=added.append)
    monkeypatch.setattr(
        execution, "settle", lambda session, reservation, actual: charges.append(actual) or False
    )
    run = SimpleNamespace(id="run", usage={})
    job = SimpleNamespace(
        id="job",
        execution_snapshot={
            "route": {
                "input_per_million": "8",
                "output_per_million": "40",
                "cached_input_per_million": "0.4",
                "cache_write_30m_per_million": "10",
                "cache_write_12h_per_million": "20",
            }
        },
    )
    usage = {
        "input_tokens": 3920,
        "output_tokens": 1000,
        "cached_input_tokens": 0,
        "cache_write_tokens": 2769,
        "cache_write_30m_tokens": 2769,
        "cache_write_12h_tokens": 0,
        "reasoning_tokens": 0,
    }
    diagnostic = {"validation_stage": "contract", "validation_errors": []}
    outcome = {
        "status": "failed",
        "error_code": "invalid_structured_output",
        "billing": "known",
        "usage": usage,
        "provider_diagnostics": diagnostic,
        "response_id": "resp-test",
    }
    execution.settle_run(session, job, run, outcome)
    assert charges == [Decimal("0.07689800")]
    ledger = [item for item in added if isinstance(item, CostEntry)]
    assert len(ledger) == 1 and ledger[0].state == "known"
    assert ledger[0].usage == usage
    assert run.usage["provider_diagnostics"] == diagnostic
    assert run.provider_response_id == "resp-test" and run.result is None


def test_provider_requires_dispatch():
    with pytest.raises(PermissionError):
        OpenAIProvider(api_key="fake")
    schema = strict_schema(CONTRACTS["manager"].model_json_schema())
    assert schema["additionalProperties"] is False


def test_optional_ollama_adapter_uses_schema_without_paid_api():
    from app.ollama_provider import OllamaProvider

    with httpx2.Client(
        transport=httpx2.MockTransport(
            lambda r: httpx2.Response(
                200,
                json={
                    "response": json.dumps(
                        {"result": "local", "assumptions": [], "uncertainties": []}
                    ),
                    "prompt_eval_count": 3,
                    "eval_count": 4,
                },
            )
        )
    ) as client:
        result = OllamaProvider(http_client=client).execute(snapshot(), "local", "id")
    assert result["result"]["result"] == "local"
    with pytest.raises(ValueError):
        OllamaProvider("https://untrusted.example")


def test_official_sdk_image_generation_and_edit_contracts_without_network():
    calls = []

    def handle(request):
        calls.append(request.url.path)
        return httpx2.Response(200, json={"created": 1, "data": [{"b64_json": "cG5n"}]})

    with httpx2.Client(transport=httpx2.MockTransport(handle)) as client:
        provider = OpenAIProvider(api_key="fake", authorized=True, http_client=client)
        assert (
            provider.generate_image(model="configured-image-model", prompt="original")[
                "image_base64"
            ]
            == "cG5n"
        )
        provider.generate_image(
            model="configured-image-model", prompt="edit", source=b"png-fixture"
        )
    assert calls == ["/v1/images/generations", "/v1/images/edits"]
