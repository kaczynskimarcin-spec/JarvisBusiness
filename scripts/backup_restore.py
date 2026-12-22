"""Real pg_dump/pg_restore drill confined to the Compose test-db service."""

import json
import subprocess
import uuid
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def compose(*args):
    result = subprocess.run(
        ["docker", "compose", "--project-directory", str(ROOT), "--profile", "test", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=240,
    )
    if result.returncode:
        raise RuntimeError("Isolated drill command failed: " + result.stderr[-1500:])
    return result.stdout.strip()


def main():
    suffix = uuid.uuid4().hex[:8]
    source, restored = f"jarvis_backup_drill_{suffix}", f"jarvis_restore_drill_{suffix}"
    created = []

    def sql(statement):
        return compose(
            "exec",
            "-T",
            "test-db",
            "psql",
            "-U",
            "jarvis_test",
            "-d",
            "postgres",
            "-v",
            "ON_ERROR_STOP=1",
            "-tAc",
            statement,
        )

    def snapshot(database, seed=False):
        output = compose(
            "run",
            "--rm",
            "--no-deps",
            "-e",
            f"JARVIS_DATABASE_URL=postgresql+psycopg://jarvis_test@test-db:5432/{database}",
            "-e",
            "JARVIS_API_TOKEN=isolated-drill-token-xxxxxxxxxxxxxxxx",
            "tests",
            "python",
            "-m",
            "scripts.backup_fixture",
            *(["--seed"] if seed else []),
        )
        return json.loads(output.splitlines()[-1])

    try:
        compose("up", "-d", "--wait", "test-db")
        for database in (source, restored):
            sql(f'CREATE DATABASE "{database}"')
            created.append(database)
        before = snapshot(source, seed=True)
        dump = f"/tmp/jarvis-drill-{suffix}.dump"
        compose(
            "exec", "-T", "test-db", "pg_dump", "-U", "jarvis_test", "-d", source, "-Fc", "-f", dump
        )
        compose(
            "exec",
            "-T",
            "test-db",
            "pg_restore",
            "-U",
            "jarvis_test",
            "-d",
            restored,
            "--no-owner",
            "--exit-on-error",
            dump,
        )
        after = snapshot(restored)
        assert before == after, "Restored records differ from the source"
        assert before["counts"]["jobs"] == 2 and before["counts"]["agents"] == 9
        assert before["counts"]["artifacts"] == 1 and before["counts"]["artifact_files"] == 4
        report = {
            "status": "passed",
            "completed_at": datetime.now(UTC).isoformat(),
            "source_database": source,
            "restored_database": restored,
            "before": before,
            "after": after,
            "scope": "synthetic data on test-db; DEV and n8n untouched",
        }
        target = ROOT / "artifacts/backup-restore.json"
        target.parent.mkdir(exist_ok=True)
        target.write_text(json.dumps(report, indent=2))
        print("PASS actual pg_dump/pg_restore; all table hashes and counts match")
    finally:
        for database in reversed(created):
            sql(f'DROP DATABASE "{database}" WITH (FORCE)')


if __name__ == "__main__":
    main()
