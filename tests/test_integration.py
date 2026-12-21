import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db import check_ready
from app.main import create_app
from app.models import AuditEvent, CostEntry, EffectReceipt, Job, Run
from app.queue import claim_job, enqueue, finish_job, recover_expired
from app.schemas import JobCreate
from app.worker import execute_claim

pytestmark = pytest.mark.integration


def make_job(factory, key=None, **kwargs):
    with factory.begin() as session:
        job, _ = enqueue(
            session, JobCreate(payload={"text": "hello"}, **kwargs), key or str(uuid.uuid4())
        )
        return job.id


def make_available(factory, job_id):
    with factory.begin() as session:
        session.get(Job, job_id).available_at = session.scalar(select(func.now())) - timedelta(
            seconds=1
        )


def test_migration_ready(pg_engine, factory):
    check_ready(pg_engine)


def test_api_worker_result_audit_costs(pg_engine, factory, settings):
    headers = {
        "Authorization": f"Bearer {settings.api_token.get_secret_value()}",
        "Idempotency-Key": "api-e2e-idempotent",
    }
    with TestClient(create_app(settings, pg_engine)) as client:
        assert client.get("/health/ready").status_code == 200
        response = client.post("/v1/jobs", headers=headers, json={"payload": {"text": "hello"}})
        assert response.status_code == 201
        job_id = response.json()["id"]
        replay = client.post("/v1/jobs", headers=headers, json={"payload": {"text": "hello"}})
        assert replay.status_code == 200
        assert replay.json()["id"] == job_id
        assert (
            client.post(
                "/v1/jobs", headers=headers, json={"payload": {"text": "different"}}
            ).status_code
            == 409
        )
        claim = claim_job(factory, "integration-worker")
        assert finish_job(factory, claim, execute_claim(claim))
        view = client.get(f"/v1/jobs/{job_id}", headers=headers).json()
        assert view["status"] == "succeeded"
        assert view["result"]["text"] == "hello"
        assert len(client.get(f"/v1/jobs/{job_id}/runs", headers=headers).json()) == 1
        events = client.get(f"/v1/jobs/{job_id}/audit", headers=headers).json()
        assert {e["event"] for e in events} == {"job.created", "job.claimed", "job.succeeded"}
        costs = client.get(f"/v1/jobs/{job_id}/costs", headers=headers).json()
        assert Decimal(costs[0]["amount"]) == 0
        assert client.get(f"/v1/jobs/{uuid.uuid4()}", headers=headers).status_code == 404


def test_concurrent_claims_no_duplicate_execution(factory):
    ids = {make_job(factory) for _ in range(24)}

    def consume(index):
        claimed = []
        while claim := claim_job(factory, f"worker-{index}"):
            assert finish_job(
                factory, claim, {"status": "succeeded", "result": {"ok": True}, "usage": {}}
            )
            claimed.append(claim.job_id)
        return claimed

    with ThreadPoolExecutor(max_workers=4) as pool:
        claimed = [job for batch in pool.map(consume, range(4)) for job in batch]
    assert len(claimed) == len(set(claimed)) == len(ids)
    assert set(claimed) == ids
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(EffectReceipt)) == 24
        assert session.scalar(select(func.count()).select_from(Run)) == 24


def test_concurrent_idempotent_submission(factory):
    def submit(_):
        return make_job(factory, key="same-key-concurrently")

    with ThreadPoolExecutor(max_workers=4) as pool:
        ids = list(pool.map(submit, range(12)))
    assert len(set(ids)) == 1
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(AuditEvent)) == 1


def test_retry_and_exhaustion(factory):
    job_id = make_job(factory, max_attempts=2)
    first = claim_job(factory, "worker")
    assert finish_job(
        factory, first, {"status": "failed", "error_code": "provider_retryable", "retryable": True}
    )
    assert claim_job(factory, "worker") is None  # Backoff is enforced by the database.
    make_available(factory, job_id)
    second = claim_job(factory, "worker")
    assert second.attempt == 2
    assert finish_job(
        factory, second, {"status": "failed", "error_code": "timeout", "retryable": True}
    )
    with factory() as session:
        assert session.get(Job, job_id).status == "failed"
        assert session.scalar(select(func.count()).select_from(CostEntry)) == 2
    assert claim_job(factory, "worker") is None


def test_crash_recovery_fences_stale_result_and_effect_replay(factory):
    job_id = make_job(factory)
    stale = claim_job(factory, "crashed-worker")
    with factory.begin() as session:
        session.get(Job, job_id).lease_until = session.scalar(select(func.now())) - timedelta(
            seconds=1
        )
    assert not finish_job(
        factory, stale, {"status": "succeeded", "result": {"stale": True}, "usage": {}}
    )
    assert recover_expired(factory) == 1
    assert recover_expired(factory) == 0
    make_available(factory, job_id)
    current = claim_job(factory, "replacement-worker")
    success = {"status": "succeeded", "result": {"new": True}, "usage": {}}
    assert finish_job(factory, current, success)
    assert not finish_job(factory, current, success)
    assert not finish_job(factory, stale, success)
    with factory() as session:
        assert session.get(Job, job_id).result == {"new": True}
        assert session.scalar(select(func.count()).select_from(EffectReceipt)) == 1
        assert session.scalar(select(func.count()).select_from(Run)) == 2
        assert session.scalar(select(func.count()).select_from(CostEntry)) == 2


def test_real_provider_retry_eventually_succeeds(factory):
    with factory.begin() as session:
        job, _ = enqueue(
            session,
            JobCreate(payload={"text": "retry", "fail_until_attempt": 1}),
            "real-provider-retry",
        )
        job_id = job.id
    first = claim_job(factory, "worker")
    assert finish_job(factory, first, execute_claim(first))
    make_available(factory, job_id)
    second = claim_job(factory, "worker")
    assert finish_job(factory, second, execute_claim(second))
    with factory() as session:
        assert session.get(Job, job_id).status == "succeeded"
        assert session.scalar(select(func.sum(CostEntry.amount))) == 0
