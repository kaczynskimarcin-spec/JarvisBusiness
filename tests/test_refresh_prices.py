from app.capabilities import load_config
from scripts.refresh_prices import refresh


def test_refresh_updates_only_prices_of_known_models():
    known = {
        "id": "manager.openai.3",
        "role": "manager",
        "provider": "openai",
        "model": "gpt-6-luna",
        "complexity": 3,
        "input_per_million": "9",
        "cached_input_per_million": "9",
        "output_per_million": "9",
        "max_input_tokens": 1000,
        "max_output_tokens": 500,
        "priority": 7,
        "enabled": False,
        "price_valid_until": "2020-01-01T00:00:00+00:00",
    }
    rows = [known, {**known, "id": "x", "model": "retired"}, {**known, "provider": "mock"}]
    sent = []

    class Api:
        def request(self, method, path, body=None):
            if method == "GET":
                return rows
            sent.append((path, body))

    assert refresh(Api()) == ["manager.openai.3"]
    catalog = load_config("models.json")
    [(path, body)] = sent
    assert path == "routes/manager.openai.3"
    changed = {key for key in known if body[key] != known[key]}
    assert changed == {
        "input_per_million",
        "cached_input_per_million",
        "output_per_million",
        "price_valid_until",
    }
    assert body["price_valid_until"] == catalog["price_valid_until"]
