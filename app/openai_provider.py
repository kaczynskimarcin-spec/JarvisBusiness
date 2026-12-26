"""Official SDK adapter. Network is reachable only after the engine's durable dispatch gate."""

import json

import httpx2
import openai
from pydantic import ValidationError

from app.agent_schemas import evidence_bound_schema, structured_schema
from app.product_response import bind_response, response_contract


def strict_schema(schema):
    return structured_schema(schema)


def validation_diagnostics(error, contract):
    """Keep schema locations and error codes, never model values or validator messages."""
    fields = set()

    def collect(node):
        if isinstance(node, dict):
            fields.update(node.get("properties", {}))
            for value in node.values():
                collect(value)
        elif isinstance(node, list):
            for value in node:
                collect(value)

    collect(contract.model_json_schema())
    return [
        {
            "type": item["type"],
            "location": [
                part if isinstance(part, int) or part in fields else "<field>"
                for part in item["loc"][:12]
            ],
        }
        for item in error.errors(include_input=False, include_context=False, include_url=False)[:8]
    ]


class OpenAIProvider:
    def __init__(self, *, api_key, authorized=False, http_client=None, timeout=25):
        if not authorized:
            raise PermissionError("paid_dispatch_required")
        self.client = openai.OpenAI(
            api_key=api_key,
            base_url="https://api.openai.com/v1",
            max_retries=0,
            timeout=timeout,
            http_client=http_client or httpx2.Client(trust_env=False),
        )

    def execute(self, snapshot, text, key, *, images=None):
        contract = response_contract(snapshot["role"], text)
        options = {}
        if snapshot["route"].get("reasoning_effort"):
            options["reasoning"] = {"effort": snapshot["route"]["reasoning_effort"]}
        if snapshot["route"].get("prompt_cache_options"):
            options["prompt_cache_options"] = snapshot["route"]["prompt_cache_options"]
        content = [{"type": "input_text", "text": text}]
        if images:
            if not snapshot["route"].get("vision_quote_verified"):
                raise PermissionError("separate_vision_quote_required")
            if len(images) > 2 or any(
                len(item) > 350000
                or not item.startswith(("data:image/png;base64,", "data:image/jpeg;base64,"))
                for item in images
            ):
                raise ValueError("Only bounded owner-supplied inline images are permitted")
            content.extend(
                {
                    "type": "input_image",
                    "image_url": item,
                    "detail": snapshot["route"]["vision"]["detail"],
                }
                for item in images
            )
        try:
            response = self.client.responses.create(
                model=snapshot["route"]["model"],
                instructions=snapshot["instructions"],
                input=[{"role": "user", "content": content}],
                text={
                    "format": {
                        "type": "json_schema",
                        "name": "agent_result",
                        "strict": True,
                        "schema": strict_schema(
                            evidence_bound_schema(contract.model_json_schema(), text)
                        ),
                    }
                },
                max_output_tokens=snapshot["route"]["max_output_tokens"],
                store=False,
                truncation="disabled",
                service_tier="default",
                extra_headers={"X-Client-Request-Id": key},
                **options,
            )
        except openai.APIStatusError as exc:
            code = getattr(exc, "code", None)
            quota = code in {
                "insufficient_quota",
                "credit_balance_exhausted",
                "project_spend_limit_exceeded",
                "api_key_spend_limit_exceeded",
                "organization_spend_limit_exceeded",
            }
            rejected = exc.status_code in {400, 401, 403, 404, 422, 429}
            retry = (
                exc.status_code == 429
                and not quota
                and exc.response.headers.get("x-should-retry") != "false"
            )
            try:
                delay = min(max(float(exc.response.headers.get("retry-after", "1")), 1), 3600)
            except ValueError:
                delay = 1
            return {
                "status": "failed",
                "error_code": "openai_quota" if quota else f"openai_http_{exc.status_code}",
                "billing": "not_sent" if rejected else "unknown",
                "usage": {},
                "retryable": retry,
                "retry_after_seconds": delay,
            }
        except (openai.APIConnectionError, openai.APITimeoutError):
            return {
                "status": "failed",
                "error_code": "openai_transport_uncertain",
                "billing": "unknown",
                "usage": {},
                "retryable": False,
            }
        usage = {}
        if response.usage:
            details = response.usage.input_tokens_details
            write_details = getattr(details, "cache_write_tokens_details", None)
            usage = {
                "input_tokens": response.usage.input_tokens,
                "output_tokens": response.usage.output_tokens,
                "cached_input_tokens": getattr(details, "cached_tokens", 0) or 0,
                "cache_write_tokens": getattr(details, "cache_write_tokens", 0) or 0,
                "cache_write_30m_tokens": getattr(write_details, "ttl_30m_tokens", 0) or 0,
                "cache_write_12h_tokens": getattr(write_details, "ttl_12h_tokens", 0) or 0,
                "reasoning_tokens": getattr(
                    response.usage.output_tokens_details, "reasoning_tokens", 0
                )
                or 0,
            }
        outcome = {
            "status": "failed",
            "usage": usage,
            "billing": "known" if usage else "unknown",
            "retryable": False,
            "response_id": response.id,
            "resolved_model": response.model,
            "provider_diagnostics": {
                "response_status": response.status
                if response.status
                in {"completed", "incomplete", "failed", "cancelled", "queued", "in_progress"}
                else "unknown",
                "max_output_tokens": snapshot["route"]["max_output_tokens"],
            },
        }
        if any(
            getattr(part, "type", None) == "refusal"
            for item in response.output
            if getattr(item, "type", None) == "message"
            for part in item.content
        ):
            return {**outcome, "error_code": "openai_refusal"}
        if response.status != "completed":
            reason = getattr(response.incomplete_details, "reason", None)
            if reason in {"max_output_tokens", "content_filter"}:
                outcome["provider_diagnostics"]["incomplete_reason"] = reason
            return {**outcome, "error_code": "openai_incomplete"}
        try:
            output = contract.model_validate_json(response.output_text)
            result = bind_response(output, text)
        except ValidationError as exc:
            errors = validation_diagnostics(exc, contract)
            outcome["provider_diagnostics"].update(
                validation_stage="json"
                if any(error["type"] == "json_invalid" for error in errors)
                else "contract",
                validation_errors=errors,
            )
            return {**outcome, "error_code": "invalid_structured_output"}
        except ValueError:
            outcome["provider_diagnostics"]["validation_stage"] = "contract_value"
            return {**outcome, "error_code": "invalid_structured_output"}
        return {
            **outcome,
            "status": "succeeded",
            "result": result,
            "visual_reviewed": bool(images),
        }

    def generate_image(self, *, model, prompt, source=None):
        # Caller must reserve a separately verified image quote; never used by mock workflows.
        if source is None:
            result = self.client.images.generate(
                model=model, prompt=prompt, size="1024x1024", quality="low", n=1
            )
        else:
            result = self.client.images.edit(
                model=model,
                prompt=prompt,
                image=("source.png", source, "image/png"),
                size="1024x1024",
                quality="low",
                n=1,
            )
        return {
            "image_base64": result.data[0].b64_json,
            "usage": json.loads(result.usage.model_dump_json()) if result.usage else None,
        }

    def close(self):
        self.client.close()
