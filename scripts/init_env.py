"""Portable CI/CLI equivalent of init-env.ps1; preserves existing secrets."""

import secrets
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    target = ROOT / ".env"
    content = (
        target.read_text(encoding="utf-8")
        if target.exists()
        else (ROOT / ".env.example").read_text(encoding="utf-8")
    )
    keys = {
        "POSTGRES_PASSWORD",
        "JARVIS_DB_PASSWORD",
        "N8N_DB_PASSWORD",
        "N8N_ENCRYPTION_KEY",
        "N8N_RUNNERS_AUTH_TOKEN",
        "JARVIS_API_TOKEN",
        "JARVIS_OWNER_TOKEN",
    }
    lines = content.splitlines()
    for key in sorted(keys):
        matches = [i for i, line in enumerate(lines) if line.startswith(key + "=")]
        if matches:
            if not lines[matches[0]].split("=", 1)[1].strip():
                lines[matches[0]] = f"{key}={secrets.token_hex(32)}"
        else:
            lines.append(f"{key}={secrets.token_hex(32)}")
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    target.chmod(0o600)
    print("Local .env ready; existing non-empty secrets preserved")


if __name__ == "__main__":
    main()
