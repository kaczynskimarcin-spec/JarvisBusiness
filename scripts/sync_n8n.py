"""Install the caller credential and inactive JARVIS workflows. Never activates a schedule."""

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def compose(*args):
    result = subprocess.run(
        ["docker", "compose", "--project-directory", str(ROOT), *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=180,
    )
    if result.returncode:
        raise RuntimeError("n8n setup failed: " + result.stderr[-1200:])
    return result.stdout.strip()


def main():
    values = dict(
        line.split("=", 1)
        for line in (ROOT / ".env").read_text().splitlines()
        if "=" in line and not line.startswith("#")
    )
    target = ROOT / ".tools/n8n-caller-credential.json"
    target.parent.mkdir(exist_ok=True)
    try:
        target.write_text(
            json.dumps(
                [
                    {
                        "id": "jarvis-caller",
                        "name": "JARVIS Caller Bearer",
                        "type": "httpHeaderAuth",
                        "data": {
                            "name": "Authorization",
                            "value": "Bearer " + values["JARVIS_API_TOKEN"],
                        },
                    }
                ]
            )
        )
        compose("cp", str(target), "n8n:/tmp/jarvis-caller-credential.json")
        compose(
            "exec",
            "-T",
            "n8n",
            "n8n",
            "import:credentials",
            "--input=/tmp/jarvis-caller-credential.json",
        )
        compose("exec", "-T", "n8n", "n8n", "import:workflow", "--separate", "--input=/workflows")
        count = compose(
            "exec",
            "-T",
            "postgres",
            "psql",
            "-U",
            "postgres",
            "-d",
            "n8n",
            "-tAc",
            "SELECT count(*) FROM credentials_entity WHERE id='jarvis-caller'",
        )
        active = compose(
            "exec",
            "-T",
            "postgres",
            "psql",
            "-U",
            "postgres",
            "-d",
            "n8n",
            "-tAc",
            "SELECT count(*) FROM workflow_entity WHERE id LIKE 'jarvis-%' AND active=true",
        )
        assert count == "1" and active == "0"
        print("PASS n8n caller credential installed; JARVIS schedules remain inactive")
    finally:
        target.unlink(missing_ok=True)
        compose(
            "exec",
            "--user",
            "root",
            "-T",
            "n8n",
            "node",
            "-e",
            "require('fs').rmSync('/tmp/jarvis-caller-credential.json',{force:true})",
        )


if __name__ == "__main__":
    main()
