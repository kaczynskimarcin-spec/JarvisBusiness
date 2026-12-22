import sys
import tempfile

import pytest
from sqlalchemy import func, select

from app.agent_schemas import AgentJobCreate
from app.bootstrap import seed
from app.errors import DomainError
from app.execution import enqueue_agent
from app.models import Artifact, ArtifactFile, Job
from app.product_factory import _run
from app.queue import claim_job, finish_job
from app.worker import execute_claim


def test_native_environment_is_secret_free_and_timeout_is_enforced(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_OPENAI_API_KEY", "fake-test-marker")
    monkeypatch.setenv("JARVIS_DATABASE_URL", "fake-test-marker")
    probe = "import os;print(any(k.startswith('JARVIS_') for k in os.environ))"
    _run([sys.executable, "-c", probe], tmp_path)
    assert (tmp_path / "native.log").read_text().strip() == "False"
    with pytest.raises(DomainError, match="product_tool_unavailable_or_timeout"):
        _run([sys.executable, "-c", "import time;time.sleep(5)"], tmp_path, timeout=0.1)


@pytest.mark.integration
def test_unexpected_generator_failure_retains_provider_billing(factory, settings):
    with factory.begin() as s:
        seed(s)
        job, _ = enqueue_agent(
            s,
            AgentJobCreate(
                agent_id="product-creator",
                timeout_seconds=60,
                text='{"brief":{"generation":{"formats":["invalid"]}}}',
            ),
            "generator-failure-billing",
            settings,
        )
        job_id = job.id
    claim = claim_job(factory, "generator-failure", settings=settings, only_job_id=job_id)
    outcome = execute_claim(claim, settings=settings)
    assert outcome["status"] == "failed" and outcome["error_code"] == "product_generation_failed"
    assert outcome["billing"] == "known" and outcome["usage"]["input_tokens"] == 0
    finish_job(factory, claim, outcome)
    with factory() as s:
        assert s.get(Job, job_id).status == "failed"
        assert s.scalar(select(func.count()).select_from(ArtifactFile)) == 0


@pytest.mark.integration
def test_stop_native_generation_cleans_files_without_committed_artifact(
    factory, settings, tmp_path, monkeypatch
):
    original = tempfile.TemporaryDirectory

    def temporary(*args, **kwargs):
        return original(*args, **{**kwargs, "dir": tmp_path})

    monkeypatch.setattr("app.worker.tempfile.TemporaryDirectory", temporary)
    with factory.begin() as s:
        seed(s)
        job, _ = enqueue_agent(
            s,
            AgentJobCreate(
                agent_id="product-creator",
                timeout_seconds=60,
                text='{"generation":{"formats":["blender"]}}',
            ),
            "native-cancel",
            settings,
        )
        job_id = job.id
    claim = claim_job(factory, "native-cancel-worker", settings=settings, only_job_id=job_id)
    seen = []

    def stop_when_native_starts():
        logs = list(tmp_path.rglob("native.log"))
        if logs:
            seen.extend(logs)
        return bool(logs)

    outcome = execute_claim(claim, heartbeat=stop_when_native_starts, settings=settings)
    assert seen and outcome["error_code"] == "owner_stopped"
    assert not list(tmp_path.iterdir())
    finish_job(factory, claim, outcome)
    with factory() as s:
        assert s.get(Job, job_id).status == "failed"
        assert s.scalar(select(func.count()).select_from(Artifact)) == 0
        assert s.scalar(select(func.count()).select_from(ArtifactFile)) == 0
