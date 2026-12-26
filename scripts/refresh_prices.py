"""Copy the verified price catalog onto existing routes. Never enables or adds a route."""

import json

from app.capabilities import load_config
from app.local_client import LocalAPI

FIELDS = (
    "id",
    "role",
    "provider",
    "model",
    "complexity",
    "max_input_tokens",
    "max_output_tokens",
    "priority",
    "enabled",
)


def refresh(api):
    catalog = load_config("models.json")
    models = {model["id"]: model for model in catalog["models"].values()}
    updated = []
    for route in api.request("GET", "routes"):
        model = models.get(route["model"])
        if route["provider"] != "openai" or model is None:
            continue  # An unknown model keeps its old expiry and stays blocked after it.
        api.request(
            "PUT",
            "routes/" + route["id"],
            {
                **{key: route[key] for key in FIELDS},
                "input_per_million": model["input"],
                "cached_input_per_million": model["cached"],
                "output_per_million": model["output"],
                "price_valid_until": catalog["price_valid_until"],
            },
        )
        updated.append(route["id"])
    return updated


if __name__ == "__main__":
    print(json.dumps({"updated_routes": len(refresh(LocalAPI()))}))
