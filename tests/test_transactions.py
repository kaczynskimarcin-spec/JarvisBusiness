import pytest
from sqlalchemy import event, func, select

from app.models import EffectReceipt, Job
from app.queue import claim_job, enqueue, finish_job
from app.schemas import JobCreate

pytestmark = pytest.mark.integration


def test_finalize_rollback_does_not_leave_partial_effect(factory):
    with factory.begin() as session:
        job, _ = enqueue(session, JobCreate(payload={"text": "atomic"}), "transaction-rollback")
        job_id = job.id
    claim = claim_job(factory, "transaction-worker")
    outcome = {"status": "succeeded", "result": {"atomic": True}, "usage": {}}

    def reject_commit(session):
        session.flush()
        raise RuntimeError("simulated database commit failure")

    event.listen(factory, "before_commit", reject_commit)
    try:
        with pytest.raises(RuntimeError, match="simulated database commit failure"):
            finish_job(factory, claim, outcome)
    finally:
        event.remove(factory, "before_commit", reject_commit)
    with factory() as session:
        assert session.get(Job, job_id).status == "running"
        assert session.scalar(select(func.count()).select_from(EffectReceipt)) == 0
    assert finish_job(factory, claim, outcome)
    assert not finish_job(factory, claim, outcome)
    with factory() as session:
        assert session.get(Job, job_id).status == "succeeded"
        assert session.scalar(select(func.count()).select_from(EffectReceipt)) == 1
