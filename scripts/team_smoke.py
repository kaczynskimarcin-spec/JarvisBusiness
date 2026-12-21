"""Real API + worker team acceptance flow, always MOCK; owner gate is offline-prototype-only."""

import io
import json
import subprocess
import time
import urllib.request
import uuid
import zipfile
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    values = dict(
        line.split("=", 1)
        for line in (ROOT / ".env").read_text().splitlines()
        if "=" in line and not line.startswith("#")
    )

    def api(path, body=None, owner=False):
        headers = {"Authorization": "Bearer " + values["JARVIS_API_TOKEN"]}
        if body is not None:
            headers.update(
                {"Content-Type": "application/json", "Idempotency-Key": str(uuid.uuid4())}
            )
        if owner:
            headers["X-Owner-Token"] = values["JARVIS_OWNER_TOKEN"]
        req = urllib.request.Request(
            "http://127.0.0.1:8100/v1/" + path,
            data=json.dumps(body).encode() if body is not None else None,
            headers=headers,
        )
        with urllib.request.urlopen(req, timeout=30) as response:
            return response.read() if path.endswith("/download") else json.load(response)

    assert api("system")["mode"] == "MOCK"
    workflow = api(
        "workflows",
        {
            "title": "Acceptance: original workbook",
            "niches": ["photography workflows", "freelancer worksheets"],
        },
    )
    workflow_id = workflow["id"]
    deadline = time.monotonic() + 240
    while time.monotonic() < deadline:
        state = api("workflows/" + workflow_id)
        if state["status"] == "failed":
            raise AssertionError(state)
        if state["status"] == "waiting_approval":
            api(
                "approvals/" + state["gate_approval_id"] + "/decision",
                {
                    "decision": "approve",
                    "reason": "Acceptance: offline MOCK prototype; no publication or paid calls",
                },
                owner=True,
            )
        if state["status"] == "completed":
            break
        time.sleep(1)
    assert state["status"] == "completed", state
    assert len(state["stages"]) == 11
    assert all(stage["job"]["result"]["simulation"] for stage in state["stages"])
    query = (
        "SELECT count(DISTINCT j.payload::text) FROM jobs j "
        "JOIN workflow_stages s ON s.job_id=j.id "
        f"WHERE s.workflow_id='{workflow_id}' AND s.stage IN ('manager','reviewer')"
    )
    distinct = subprocess.check_output(
        [
            "docker",
            "compose",
            "exec",
            "-T",
            "postgres",
            "psql",
            "-U",
            "postgres",
            "-d",
            "jarvis",
            "-tAc",
            query,
        ],
        cwd=ROOT,
        text=True,
    ).strip()
    assert distinct == "1"
    artifact = next(a for a in api("artifacts") if a["workflow_id"] == workflow_id)
    package = api("artifacts/" + artifact["id"] + "/download")
    with zipfile.ZipFile(io.BytesIO(package)) as archive:
        assert {"original-workbook.html", "manifest.json", "qa.json"} <= set(archive.namelist())
        assert json.loads(archive.read("qa.json"))["passed"]
        assert b"<script" not in archive.read("original-workbook.html")
    assert len(api("agents")) == 9
    budgets = api("budgets")
    system = next(row for row in budgets if row["key"] == "system")
    assert float(system["spent_usd"]) == float(system["held_usd"]) == 0
    report = {
        "status": "passed",
        "completed_at": datetime.now(UTC).isoformat(),
        "workflow_id": workflow_id,
        "stages": 11,
        "roles": 9,
        "mode": "MOCK",
        "api_cost_usd": "0",
        "independent_first_inputs_equal": True,
        "artifact_id": artifact["id"],
        "zip_valid": True,
        "scope": "actual software workflow, simulated AI and no business sales",
    }
    (ROOT / "artifacts/team-smoke.json").write_text(json.dumps(report, indent=2))
    print("PASS 9 roles / 11 stages / independent decisions / owner gate / ZIP / zero API cost")


if __name__ == "__main__":
    main()
