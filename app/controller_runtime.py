"""One failure boundary for each controller; no payloads or exception text in logs."""

import logging

from app.errors import DomainError

logger = logging.getLogger(__name__)


def failure_code(exc):
    return exc.code if isinstance(exc, DomainError) else "controller_execution_failed"


def run_controller(name, operation):
    try:
        operation()
    except Exception as exc:
        logger.error(
            "controller_failed",
            extra={"event": "controller.failed." + name, "error_type": type(exc).__name__},
        )


def expire_approvals(factory):
    from app.approvals import expire_pending

    with factory.begin() as session:
        expire_pending(session)


def advance_controller(name, factory, settings):
    # Imports belong inside the failure boundary as well.
    if name == "approvals":
        expire_approvals(factory)
    elif name == "workflows":
        from app.workflows import advance_workflows

        advance_workflows(factory, settings)
    elif name == "workflow_costs":
        from app.workflows import refresh_costs

        refresh_costs(factory)
    elif name == "commerce":
        from app.commerce_coordination import advance_commerce

        advance_commerce(factory, settings)
    elif name == "evaluations":
        from app.evaluations import advance_evaluations

        advance_evaluations(factory, settings)
    elif name == "commerce_feedback":
        from app.commerce_feedback import advance_feedback

        advance_feedback(factory, settings)
    elif name == "campaign_learning":
        from app.learning_analysis import capture_terminal_campaigns

        capture_terminal_campaigns(factory)
    elif name == "recovery":
        from app.queue import recover_expired

        recover_expired(factory)


def advance_controllers(factory, settings):
    for name in (
        "approvals",
        "workflows",
        "workflow_costs",
        "commerce",
        "commerce_feedback",
        "campaign_learning",
        "evaluations",
        "recovery",
    ):
        run_controller(name, lambda current=name: advance_controller(current, factory, settings))
