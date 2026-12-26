"""A temporary database outage must not discard a result that was already paid for."""

import uuid

import pytest
from sqlalchemy import event, func, select
from sqlalchemy.exc import IntegrityError, OperationalError

from app import worker
from app.models import CostEntry, Job, Run
from app.queue import Claim, claim_job, enqueue
from app.schemas import JobCreate


def claim():
    return Claim(uuid.uuid4(), uuid.uuid4(), 1, {}, 1, "outage-key")


def outage():
    return OperationalError("SELECT 1", {}, Exception("connection lost"))


def test_finalize_retries_the_write_with_the_original_outcome(monkeypatch):
    seen, delays = [], []

    def finish(factory, current, outcome):
        seen.append(dict(outcome))
        outcome.update(status="failed", error_code="mutated_by_failed_attempt")
        if len(seen) < 3:
            raise outage()
        return True

    monkeypatch.setattr(worker, "finish_job", finish)
    original = {"status": "succeeded", "result": {"paid": True}, "usage": {"input_tokens": 5}}
    assert worker.finalize(None, claim(), original, 100, sleep=delays.append, clock=lambda: 0)
    assert seen == [original] * 3
    assert original["status"] == "succeeded"
    assert delays == [0.25, 0.5]


def test_finalize_stops_at_the_lease_deadline(monkeypatch):
    now = [0.0]

    def finish(*args):
        raise outage()

    monkeypatch.setattr(worker, "finish_job", finish)
    with pytest.raises(OperationalError):
        worker.finalize(
            None,
            claim(),
            {},
            5,
            sleep=lambda seconds: now.__setitem__(0, now[0] + seconds),
            clock=lambda: now[0],
        )
    assert now[0] == 5


def test_finalize_does_not_retry_permanent_errors(monkeypatch):
    calls = []

    def finish(*args):
        calls.append(1)
        raise IntegrityError("INSERT", {}, Exception("constraint"))

    monkeypatch.setattr(worker, "finish_job", finish)
    with pytest.raises(IntegrityError):
        worker.finalize(None, claim(), {}, 100, sleep=lambda _: None, clock=lambda: 0)
    assert calls == [1]


def test_progress_outage_is_not_an_owner_stop():
    def unavailable():
        raise outage()

    assert worker.tolerate_db_outage(unavailable) is False
    assert worker.tolerate_db_outage(lambda: True) is True


@pytest.mark.integration
def test_result_and_cost_survive_lost_commits(factory):
    with factory.begin() as session:
        job, _ = enqueue(session, JobCreate(payload={"text": "paid"}), "finalize-outage")
        job_id = job.id
    current = claim_job(factory, "outage-worker")
    failures = [1, 1]

    def lose_connection(session):
        session.flush()
        if failures:
            failures.pop()
            raise outage()

    event.listen(factory, "before_commit", lose_connection)
    try:
        assert worker.finalize(
            factory,
            current,
            {"status": "succeeded", "result": {"kept": True}, "usage": {}},
            worker.time.monotonic() + 20,
            sleep=lambda _: None,
        )
    finally:
        event.remove(factory, "before_commit", lose_connection)
    with factory() as session:
        assert session.get(Job, job_id).status == "succeeded"
        assert session.get(Job, job_id).result == {"kept": True}
        assert session.scalar(select(func.count()).select_from(Run)) == 1
        assert session.scalar(select(func.count()).select_from(CostEntry)) == 1
