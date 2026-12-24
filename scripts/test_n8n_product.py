"""Run only a generated manual/Set workflow in a throwaway, networkless n8n container."""

import argparse
import base64
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--host-generator",
        action="store_true",
        help="Generate on the prepared CI host before building the runtime image",
    )
    args = parser.parse_args()
    output = ROOT / "artifacts/product-compat"
    output.mkdir(parents=True, exist_ok=True)
    # Generator container has no credentials, network or connection to DEV n8n.
    generate = (
        "from app.mock_agents import execute;"
        "from app.product_factory import build_files;from app.product_specs import ProductSpec;"
        "p=execute({'role':'product_creator'}, '{}')['result'];"
        "b=build_files(p,ProductSpec(formats=['n8n']));"
        "print(b['files']['workflow.n8n.json'])"
    )
    command = (
        [sys.executable, "-c", generate]
        if args.host_generator
        else [
            "docker",
            "run",
            "--rm",
            "--network",
            "none",
            "jarvisbusiness-app:dev",
            "python",
            "-c",
            generate,
        ]
    )
    generated = subprocess.run(
        command,
        cwd=ROOT,
        check=True,
        capture_output=True,
        timeout=60,
    )
    # The unprivileged container never needs write access to the host filesystem.
    (output / "workflow.json").write_bytes(
        base64.b64decode(generated.stdout.strip(), validate=True)
    )
    workflow = json.loads((output / "workflow.json").read_text())
    workflow["id"] = "JarvisOfflineProductCheck"
    (output / "workflow-check.json").write_text(json.dumps(workflow), encoding="utf-8")
    (output / "workflow-check.json").chmod(0o644)  # Public synthetic fixture, read by n8n UID 1000.
    result = subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--network",
            "none",
            "--mount",
            f"type=bind,source={output / 'workflow-check.json'},"
            "target=/work/workflow.json,readonly",
            "-e",
            "N8N_DIAGNOSTICS_ENABLED=false",
            "-e",
            "N8N_VERSION_NOTIFICATIONS_ENABLED=false",
            "-e",
            "N8N_USER_FOLDER=/tmp/n8n-product-check",
            "--entrypoint",
            "/bin/sh",
            "docker.n8n.io/n8nio/n8n:3.6.8",
            "-c",
            "n8n import:workflow --input=/work/workflow.json && "
            "n8n execute --id=JarvisOfflineProductCheck --rawOutput",
        ],
        capture_output=True,
        timeout=120,
    )
    text = (result.stdout + result.stderr).decode(errors="replace")
    (output / "execution.log").write_text(text, encoding="utf-8")
    if result.returncode or '"product": "Original product"' not in text:
        raise RuntimeError("Offline n8n compatibility failed; inspect generated execution.log")
    report = {
        "passed": True,
        "network": "none",
        "container": "ephemeral",
        "workflow_active": False,
        "nodes": ["manualTrigger", "set"],
        "result": {"product": "Original product"},
        "paid_api_calls": 0,
    }
    (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("PASS offline n8n execution: generated Manual Trigger -> Set; no network, no publication")


if __name__ == "__main__":
    main()
