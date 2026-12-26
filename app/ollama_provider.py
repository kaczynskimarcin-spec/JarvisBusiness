"""Optional local structured-output adapter; no automatic fallback or installation."""

import httpx2

from app.product_response import bind_response, response_contract


class OllamaProvider:
    def __init__(self, base_url="http://127.0.0.1:11434", http_client=None):
        from urllib.parse import urlparse

        parsed = urlparse(base_url)
        if parsed.scheme != "http" or parsed.hostname not in {
            "127.0.0.1",
            "localhost",
            "host.docker.internal",
        }:
            raise ValueError("Ollama must be an explicitly configured local endpoint")
        self.base_url = base_url.rstrip("/")
        self.client = http_client or httpx2.Client(trust_env=False, timeout=30)

    def execute(self, snapshot, text, key):
        contract = response_contract(snapshot["role"], text)
        response = self.client.post(
            self.base_url + "/api/generate",
            json={
                "model": snapshot["route"]["model"],
                "system": snapshot["instructions"],
                "prompt": text,
                "format": contract.model_json_schema(),
                "stream": False,
                "options": {"num_predict": snapshot["route"]["max_output_tokens"]},
            },
        )
        response.raise_for_status()
        body = response.json()
        result = contract.model_validate_json(body["response"])
        return {
            "status": "succeeded",
            "result": bind_response(result, text),
            "billing": "known",
            "usage": {
                "input_tokens": body.get("prompt_eval_count", 0),
                "output_tokens": body.get("eval_count", 0),
            },
        }

    def close(self):
        self.client.close()
