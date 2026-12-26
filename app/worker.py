import argparse
import copy
import logging
import multiprocessing
import os
import signal
import socket
import tempfile
import time
import uuid
from pathlib import Path

from sqlalchemy import exc as db_errors

from app.config import get_settings
from app.db import build_engine, check_ready, session_factory
from app.errors import DomainError
from app.logging_config import configure_logging
from app.providers import MockProvider, RetryableProviderError
from app.queue import Claim, claim_job, finish_job
from app.schemas import MockInput

logger = logging.getLogger(__name__)
HEARTBEAT = Path(os.environ.get("JARVIS_HEARTBEAT_FILE", "/tmp/jarvis-worker-heartbeat"))


def _child(
    connection,
    payload,
    attempt,
    key,
    kind="mock.echo",
    snapshot=None,
    runtime=None,
    tool_directory=None,
):
    try:
        if os.name == "posix":
            os.setsid()  # Kill the complete native-tool process group on timeout/cancel.
        if tool_directory:
            tempfile.tempdir = tool_directory
        configure_logging()
        if kind == "agent.execute":
            from app.mock_agents import execute

            if snapshot["route"]["provider"] == "mock":
                response_started = time.monotonic()
                outcome = execute(snapshot, payload["text"])
            else:
                from app.openai_provider import OpenAIProvider

                if not runtime or not runtime.paid_calls_enabled or runtime.mode != "LIVE":
                    raise PermissionError("paid_execution_disabled")
                provider = OpenAIProvider(
                    api_key=runtime.openai_api_key.get_secret_value(),
                    authorized=True,
                    timeout=max(0.1, runtime._job_timeout - 1),
                )
                try:
                    images = [
                        item["data_url"]
                        for item in (snapshot.get("visual_input") or {}).get("images", [])
                    ]
                    response_started = time.monotonic()
                    outcome = provider.execute(
                        snapshot, payload["text"], key, images=images or None
                    )
                finally:
                    provider.close()
            outcome["adapter_seconds"] = round(time.monotonic() - response_started, 6)
            outcome["provider_status"] = outcome["status"]
            from app.product_engine import prepare_product

            try:
                connection.send(
                    outcome
                    if snapshot.get("team_phase") == "communication"
                    else prepare_product(outcome, snapshot, payload["text"])
                )
            except Exception as exc:
                # Tool failure must retain real provider usage and billing evidence.
                outcome.update(
                    status="failed",
                    error_code=exc.code
                    if isinstance(exc, DomainError)
                    else "product_generation_failed",
                    retryable=False,
                )
                connection.send(outcome)
            return
        result = MockProvider().execute(
            MockInput.model_validate(payload), attempt=attempt, idempotency_key=key
        )
        connection.send({"status": "succeeded", "result": result.result, "usage": result.usage})
    except RetryableProviderError:
        connection.send({"status": "failed", "error_code": "provider_retryable", "retryable": True})
    except DomainError as exc:
        connection.send({"status": "failed", "error_code": exc.code, "retryable": False})
    except Exception:
        connection.send({"status": "failed", "error_code": "provider_error", "retryable": False})
    finally:
        connection.close()


def execute_claim(claim: Claim, heartbeat=None, settings=None) -> dict:
    # A process, rather than a thread, lets us actually stop timed-out computation.
    context = multiprocessing.get_context("spawn")
    receiver, sender = context.Pipe(duplex=False)
    tool_directory = tempfile.TemporaryDirectory(prefix="jarvis-run-")
    process = context.Process(
        target=_child,
        args=(
            sender,
            claim.payload,
            claim.attempt,
            claim.idempotency_key,
            claim.kind,
            claim.snapshot,
            settings,
            tool_directory.name,
        ),
        daemon=True,
    )
    deadline = time.monotonic() + claim.timeout_seconds
    try:
        process.start()
        sender.close()
        while time.monotonic() < deadline:
            if heartbeat:
                if heartbeat():
                    return {"status": "failed", "error_code": "owner_stopped", "retryable": False}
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
            if os.name == "posix":
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            process.join(timeout=0.1)
            if process.is_alive():
                process.terminate()
                process.join(timeout=2)
            if process.is_alive():
                process.kill()
                process.join(timeout=2)
            process.close()
        tool_directory.cleanup()


# Connection loss and pool exhaustion are temporary; constraint/programming errors are not.
TRANSIENT_DB_ERRORS = (
    db_errors.OperationalError,
    db_errors.InterfaceError,
    db_errors.TimeoutError,
)


def finalize(factory, claim, outcome, deadline, *, sleep=time.sleep, clock=time.monotonic):
    """Retry only the local write, never the provider call, until our lease ends.

    A commit whose acknowledgement was lost is safe: the next try is fenced by finish_job.
    """
    delay = 0.25
    while True:
        try:
            # finish_job enriches its outcome in place; every attempt needs the original.
            return finish_job(factory, claim, copy.deepcopy(outcome))
        except TRANSIENT_DB_ERRORS as exc:
            remaining = deadline - clock()
            if remaining <= 0:
                raise
            logger.warning(
                "finalize_retry",
                extra={
                    "event": "job.finalize_retry",
                    "job_id": str(claim.job_id),
                    "error_type": type(exc).__name__,
                },
            )
            sleep(min(delay, remaining))
            delay = min(delay * 2, 4)


def tolerate_db_outage(operation):
    """Telemetry and stop polling must not kill a call that may already be billed."""
    try:
        return operation()
    except TRANSIENT_DB_ERRORS as exc:
        logger.warning(
            "progress_unavailable",
            extra={"event": "worker.progress_unavailable", "error_type": type(exc).__name__},
        )
        return False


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

    last_beat = [0.0, None]

    def heartbeat(job_id=None, *, stopped=False):
        HEARTBEAT.touch()
        if stopped or job_id != last_beat[1] or time.monotonic() - last_beat[0] >= 5:
            from app.telemetry import worker_heartbeat

            worker_heartbeat(factory, worker_id, settings.mode, job_id, stopped=stopped)
            last_beat[:] = [time.monotonic(), job_id]

    try:
        while not stopping:
            try:
                check_ready(engine)
                from app.controller_runtime import advance_controllers

                # Failure in one controller must not prevent lease recovery or claim.
                advance_controllers(factory, settings)
                claim_started = time.monotonic()
                claim = claim_job(
                    factory,
                    worker_id,
                    settings.lease_grace_seconds,
                    settings,
                    include_paid=settings.mode == "LIVE",
                )
                heartbeat(claim.job_id if claim else None)
                if claim:
                    from app.errors import DomainError
                    from app.execution import dispatch

                    try:
                        dispatch(factory, claim, settings)
                        settings._job_timeout = claim.timeout_seconds
                        from app.models import Job

                        last_check = [0.0]

                        def progress(current_claim=claim, check_state=last_check):
                            tolerate_db_outage(lambda: heartbeat(current_claim.job_id))
                            if time.monotonic() - check_state[0] < 1:
                                return False
                            check_state[0] = time.monotonic()

                            def stop_requested():
                                with factory() as session:
                                    return session.get(Job, current_claim.job_id).cancel_requested

                            return tolerate_db_outage(stop_requested)

                        outcome = execute_claim(claim, progress, settings)
                    except DomainError as exc:
                        outcome = {
                            "status": "failed",
                            "error_code": exc.code,
                            "retryable": False,
                            "billing": "not_sent",
                        }
                    accepted = finalize(
                        factory,
                        claim,
                        outcome,
                        claim_started + claim.timeout_seconds + settings.lease_grace_seconds,
                    )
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
        try:
            heartbeat(stopped=True)
        except Exception:
            pass  # A stopped worker is also detected by heartbeat expiry when DB is unavailable.
        HEARTBEAT.unlink(missing_ok=True)
        engine.dispose()


if __name__ == "__main__":
    main()
