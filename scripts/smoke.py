"""Real DEV acceptance test. Only mutates this project's containers and mock jobs.

Run with the stack already up: python scripts/smoke.py
Restarts JARVIS services and kills a JARVIS worker to verify crash recovery.
Never deletes volumes or touches another Compose project.
"""

import json
import subprocess
import time
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API = "http://127.0.0.1:8100"


def compose(*args):
    result = subprocess.run(
        ["docker", "compose", "--project-directory", str(ROOT), *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=360,
    )
    if result.returncode:
        raise RuntimeError(f"Compose command failed: {' '.join(args[:3])}; {result.stderr[-2000:]}")
    return result.stdout.strip()


def main():
    secrets = dict(
        line.split("=", 1)
        for line in (ROOT / ".env").read_text().splitlines()
        if "=" in line and not line.startswith("#")
    )
    token = secrets["JARVIS_API_TOKEN"]
    report = {"started_at": datetime.now(UTC).isoformat(), "checks": {}}

    def api(path, body=None, key=None):
        headers = {"Authorization": f"Bearer {token}"}
        if body is not None:
            headers.update(
                {"Content-Type": "application/json", "Idempotency-Key": key or str(uuid.uuid4())}
            )
        request = urllib.request.Request(
            API + path,
            data=json.dumps(body).encode() if body is not None else None,
            headers=headers,
        )
        with urllib.request.urlopen(request, timeout=10) as response:
            return json.load(response)

    def wait_for(path, predicate, timeout=90):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                result = api(path)
                if predicate(result):
                    return result
            except (urllib.error.URLError, TimeoutError, ConnectionError):
                pass
            time.sleep(0.15)
        raise AssertionError(f"Timed out waiting for {path}")

    def terminal(job_id, status="succeeded"):
        result = wait_for(f"/v1/jobs/{job_id}", lambda r: r["status"] in {"succeeded", "failed"})
        assert result["status"] == status, result
        return result

    def check(name):
        report["checks"][name] = "passed"
        print(f"PASS {name}", flush=True)

    wait_for("/health/ready", lambda r: r["status"] == "ready")
    check("api_postgresql_readiness")
    compose("exec", "-T", "api", "alembic", "check")
    check("migration_schema_matches_models")
    with urllib.request.urlopen("http://127.0.0.1:5688/healthz/readiness", timeout=10) as response:
        assert response.status == 200
    with urllib.request.urlopen("http://127.0.0.1:5688/", timeout=10) as response:
        assert response.status == 200
    compose(
        "exec",
        "-T",
        "n8n",
        "node",
        "-e",
        "fetch('http://api:8100/health/ready').then(r=>process.exit(r.ok?0:1))",
    )
    check("n8n_ui_database_and_internal_api_connectivity")

    key = "smoke-" + str(uuid.uuid4())
    body = {"payload": {"text": "acceptance-persistent"}}
    original = api("/v1/jobs", body, key)
    replay = api("/v1/jobs", body, key)
    assert original["id"] == replay["id"]
    persisted = terminal(original["id"])
    assert persisted["result"]["text"] == "acceptance-persistent"
    check("api_worker_result_and_request_idempotency")

    # Real independent container processes, not only competing DB connections.
    compose("up", "-d", "--no-deps", "--scale", "worker=2", "worker")

    def submit(index):
        return api("/v1/jobs", {"payload": {"text": f"concurrency-{index}", "delay_ms": 100}})["id"]

    with ThreadPoolExecutor(max_workers=4) as pool:
        job_ids = list(pool.map(submit, range(16)))
    for job_id in job_ids:
        result = terminal(job_id)
        assert result["attempts"] == 1
        assert len(api(f"/v1/jobs/{job_id}/runs")) == 1
    workers = {run["worker_id"] for job_id in job_ids for run in api(f"/v1/jobs/{job_id}/runs")}
    assert len(workers) == 2, workers
    check("two_container_workers_16_jobs_without_duplicates")
    compose("up", "-d", "--no-deps", "--scale", "worker=1", "worker")

    retry = api("/v1/jobs", {"payload": {"text": "retry", "fail_until_attempt": 1}})
    assert terminal(retry["id"])["attempts"] == 2
    check("retry_then_success")
    timeout = api(
        "/v1/jobs",
        {
            "payload": {"text": "timeout", "delay_ms": 5000},
            "timeout_seconds": 0.3,
            "max_attempts": 2,
        },
    )
    failed = terminal(timeout["id"], "failed")
    assert failed["attempts"] == 2 and failed["error_code"] == "timeout"
    check("hard_timeout_and_retry_exhaustion")

    crash = api(
        "/v1/jobs",
        {"payload": {"text": "recover-after-kill", "delay_ms": 1500}, "timeout_seconds": 5},
    )
    wait_for(f"/v1/jobs/{crash['id']}", lambda r: r["status"] == "running")
    compose("kill", "-s", "SIGKILL", "worker")
    compose("up", "-d", "--no-deps", "worker")
    recovered = terminal(crash["id"])
    assert recovered["attempts"] == 2
    runs = api(f"/v1/jobs/{crash['id']}/runs")
    assert runs[0]["error_code"] == "lease_expired"
    assert runs[1]["status"] == "succeeded"
    check("worker_sigkill_lease_recovery")

    compose(
        "exec",
        "-T",
        "n8n",
        "n8n",
        "import:workflow",
        "--input=/workflows/mock-health-schedule.json",
    )
    disabled = compose(
        "exec",
        "-T",
        "postgres",
        "psql",
        "-U",
        "postgres",
        "-d",
        "n8n",
        "-tAc",
        "SELECT count(*) FROM workflow_entity WHERE id='JarvisHealth0001' AND active=false",
    )
    assert disabled == "1", disabled
    check("schedule_imported_and_inactive")

    # Stop and recreate containers, retaining named volumes; stronger than a process restart.
    compose("down", "--timeout", "15")
    compose("up", "-d", "--wait", "--wait-timeout", "180")
    after = wait_for(f"/v1/jobs/{original['id']}", lambda r: r["status"] == "succeeded")
    assert after["result"] == persisted["result"]
    assert len(api(f"/v1/jobs/{original['id']}/runs")) == 1
    disabled = compose(
        "exec",
        "-T",
        "postgres",
        "psql",
        "-U",
        "postgres",
        "-d",
        "n8n",
        "-tAc",
        "SELECT count(*) FROM workflow_entity WHERE id='JarvisHealth0001' AND active=false",
    )
    assert disabled == "1"
    check("postgres_jobs_and_n8n_workflow_survive_container_recreation")

    total = compose(
        "exec",
        "-T",
        "postgres",
        "psql",
        "-U",
        "postgres",
        "-d",
        "jarvis",
        "-tAc",
        "SELECT coalesce(sum(amount),0) FROM cost_entries",
    )
    assert Decimal(total) == 0
    duplicate = compose(
        "exec",
        "-T",
        "postgres",
        "psql",
        "-U",
        "postgres",
        "-d",
        "jarvis",
        "-tAc",
        "SELECT count(*) FROM (SELECT job_id FROM effect_receipts "
        "GROUP BY job_id HAVING count(*)>1) d",
    )
    assert duplicate == "0"
    check("zero_cost_and_unique_effect_receipts")
    report["api_cost_pln"] = total
    report["persistent_job_id"] = original["id"]
    report["finished_at"] = datetime.now(UTC).isoformat()
    report["services"] = [
        json.loads(line) for line in compose("ps", "--format", "json").splitlines()
    ]
    target = ROOT / "artifacts/smoke.json"
    target.parent.mkdir(exist_ok=True)
    target.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("Acceptance report: artifacts/smoke.json")


if __name__ == "__main__":
    main()
