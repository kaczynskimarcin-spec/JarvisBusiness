from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def test_compose_uses_local_ports_internal_db_and_isolated_tests():
    config = yaml.safe_load((ROOT / "compose.yaml").read_text())
    assert config["name"] == "jarvisbusiness"
    assert config["services"]["api"]["ports"] == ["127.0.0.1:8100:8100"]
    assert "ports" not in config["services"]["postgres"]
    assert config["networks"]["private"]["internal"] is True
    assert config["services"]["tests"]["networks"] == ["test"]
    assert "postgres_data:/var/lib/postgresql" in config["services"]["postgres"]["volumes"]
