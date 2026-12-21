from decimal import ROUND_CEILING, Decimal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.errors import DomainError
from app.models import BudgetAccount, BudgetReservation

ZERO = Decimal("0")


def money(value):
    return Decimal(str(value)).quantize(Decimal("0.00000001"), rounding=ROUND_CEILING)


def ensure_account(session, key, limit=ZERO):
    session.execute(
        insert(BudgetAccount)
        .values(
            key=key,
            limit_usd=limit,
            held_usd=ZERO,
            spent_usd=ZERO,
            blocked=False,
        )
        .on_conflict_do_nothing(index_elements=[BudgetAccount.key])
    )


def locked_accounts(session, agent_id, job_id):
    keys = sorted(["system", f"agent:{agent_id}", f"job:{job_id}"])
    return [
        session.scalar(select(BudgetAccount).where(BudgetAccount.key == key).with_for_update())
        for key in keys
    ]


def reserve(session, job, run_id, amount, runtime_cap):
    existing = session.get(BudgetReservation, run_id)
    if existing:
        return existing
    amount = money(amount)
    accounts = locked_accounts(session, job.agent_id, job.id)
    if any(account is None for account in accounts):
        raise DomainError("budget_not_configured")
    for account in accounts:
        cap = min(account.limit_usd, runtime_cap) if account.key == "system" else account.limit_usd
        if account.blocked or account.spent_usd + account.held_usd + amount > cap:
            raise DomainError("budget_exceeded")
    for account in accounts:
        account.held_usd += amount
    reservation = BudgetReservation(
        run_id=run_id,
        job_id=job.id,
        agent_id=job.agent_id,
        amount_usd=amount,
        status="held",
        call_started=False,
    )
    session.add(reservation)
    return reservation


def settle(session, reservation, actual):
    if reservation.status == "settled":
        return False
    if actual is None:
        reservation.status = "uncertain"
        return False
    actual = money(actual)
    accounts = locked_accounts(session, reservation.agent_id, reservation.job_id)
    breached = actual > reservation.amount_usd
    for account in accounts:
        account.held_usd -= reservation.amount_usd
        account.spent_usd += actual
        if account.spent_usd + account.held_usd > account.limit_usd or breached:
            account.blocked = True
    reservation.status = "settled"
    reservation.actual_usd = actual
    return breached


def usage_cost(snapshot, usage):
    route = snapshot["route"]
    incoming = int(usage["input_tokens"])
    outgoing = int(usage["output_tokens"])
    cached = int(usage.get("cached_input_tokens", 0))
    if min(incoming, outgoing, cached) < 0 or cached > incoming:
        raise DomainError("invalid_usage")
    return money(
        (
            (incoming - cached) * Decimal(route["input_per_million"])
            + cached * Decimal(route["cached_input_per_million"])
            + outgoing * Decimal(route["output_per_million"])
        )
        / Decimal(1000000)
    )
