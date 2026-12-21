import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def test_compose_uses_local_ports_internal_db_and_isolated_tests():
    config = yaml.safe_load((ROOT / "compose.yaml").read_text())
    assert config["name"] == "jarvisbusiness"
    assert config["services"]["api"]["ports"] == ["127.0.0.1:8100:8100"]
    assert config["services"]["n8n"]["ports"] == ["127.0.0.1:5688:5678"]
    assert "ports" not in config["services"]["postgres"]
    assert config["networks"]["private"]["internal"] is True
    assert config["services"]["tests"]["networks"] == ["test"]
    assert "postgres_data:/var/lib/postgresql" in config["services"]["postgres"]["volumes"]


def test_schedule_is_disabled_and_only_checks_readiness():
    workflow = json.loads((ROOT / "n8n/workflows/mock-health-schedule.json").read_text())
    assert workflow["active"] is False
    assert len(workflow["nodes"]) == 2
    assert workflow["nodes"][1]["parameters"]["url"] == "http://api:8100/health/ready"
    assert all("credentials" not in node for node in workflow["nodes"])
