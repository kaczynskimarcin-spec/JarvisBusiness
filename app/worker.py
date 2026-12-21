import argparse
import logging
import multiprocessing
import os
import signal
import socket
import time
import uuid
from pathlib import Path

from app.config import get_settings
from app.db import build_engine, check_ready, session_factory
from app.logging_config import configure_logging
from app.providers import MockProvider, RetryableProviderError
from app.queue import Claim, claim_job, finish_job, recover_expired
from app.schemas import MockInput

logger = logging.getLogger(__name__)
HEARTBEAT = Path(os.environ.get("JARVIS_HEARTBEAT_FILE", "/tmp/jarvis-worker-heartbeat"))


def _child(connection, payload, attempt, key):
    try:
        result = MockProvider().execute(
            MockInput.model_validate(payload), attempt=attempt, idempotency_key=key
        )
        connection.send({"status": "succeeded", "result": result.result, "usage": result.usage})
    except RetryableProviderError:
        connection.send({"status": "failed", "error_code": "provider_retryable", "retryable": True})
    except Exception:
        connection.send({"status": "failed", "error_code": "provider_error", "retryable": False})
    finally:
        connection.close()


def execute_claim(claim: Claim, heartbeat=None) -> dict:
    # A process, rather than a thread, lets us actually stop timed-out computation.
    context = multiprocessing.get_context("spawn")
    receiver, sender = context.Pipe(duplex=False)
    process = context.Process(
        target=_child,
        args=(sender, claim.payload, claim.attempt, claim.idempotency_key),
        daemon=True,
    )
    deadline = time.monotonic() + claim.timeout_seconds
    try:
        process.start()
        sender.close()
        while time.monotonic() < deadline:
            if heartbeat:
                heartbeat()
            if receiver.poll(min(0.1, max(0, deadline - time.monotonic()))):
                try:
                    return receiver.recv()
                except EOFError:
                    break
            if not process.is_alive():
                break
        if time.monotonic() >= deadline:
            return {"status": "failed", "error_code": "timeout", "retryable": True}
        return {"status": "failed", "error_code": "child_crashed", "retryable": True}
    finally:
        sender.close()
        receiver.close()
        if process.pid is not None:
            process.join(timeout=0.1)
            if process.is_alive():
                process.terminate()
                process.join(timeout=2)
            if process.is_alive():
                process.kill()
                process.join(timeout=2)
            process.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true", help="Process at most one available job")
    args = parser.parse_args()
    settings = get_settings()
    configure_logging(settings.log_level)
    engine = build_engine(settings)
    factory = session_factory(engine)
    worker_id = f"{socket.gethostname()}-{uuid.uuid4().hex[:8]}"
    stopping = False

    def stop(signum, frame):
        nonlocal stopping
        stopping = True

    for signum in (signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, stop)

    def heartbeat():
        HEARTBEAT.touch()

    try:
        while not stopping:
            try:
                check_ready(engine)
                recover_expired(factory)
                claim = claim_job(factory, worker_id, settings.lease_grace_seconds)
                heartbeat()
                if claim:
                    outcome = execute_claim(claim, heartbeat)
                    accepted = finish_job(factory, claim, outcome)
                    logger.info(
                        "job_finished",
                        extra={
                            "event": "job.finished" if accepted else "job.fenced",
                            "job_id": str(claim.job_id),
                        },
                    )
                if args.once:
                    break
                if not claim:
                    time.sleep(settings.poll_seconds)
            except Exception as exc:
                logger.error(
                    "worker_error",
                    extra={"event": "worker.error", "error_type": type(exc).__name__},
                )
                if args.once:
                    raise SystemExit(1) from None
                time.sleep(settings.poll_seconds)
    finally:
        HEARTBEAT.unlink(missing_ok=True)
        engine.dispose()


if __name__ == "__main__":
    main()
