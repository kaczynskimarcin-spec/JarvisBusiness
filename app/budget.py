from decimal import ROUND_CEILING, Decimal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.errors import DomainError
from app.models import BudgetAccount, BudgetReservation, Job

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
    keys = ["system", f"agent:{agent_id}", f"job:{job_id}"]
    job = session.get(Job, job_id)
    campaign = (job.execution_snapshot or {}).get("campaign") if job else None
    if campaign:
        keys.append("campaign:" + campaign["id"])
    keys.sort()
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

    def count(name, default=0):
        value = usage.get(name, default)
        if type(value) is not int or value < 0:
            raise DomainError("invalid_usage")
        return value

    incoming = count("input_tokens", None)
    outgoing = count("output_tokens", None)
    cached = count("cached_input_tokens")
    writes = count("cache_write_tokens")
    writes_30m = count("cache_write_30m_tokens")
    writes_12h = count("cache_write_12h_tokens")
    if (
        cached + writes > incoming
        or writes_30m + writes_12h != writes
        or count("reasoning_tokens") > outgoing
    ):
        raise DomainError("invalid_usage")
    input_rate = Decimal(route["input_per_million"])
    return money(
        (
            (incoming - cached - writes) * input_rate
            + cached * Decimal(route["cached_input_per_million"])
            + writes_30m
            * Decimal(route.get("cache_write_30m_per_million", input_rate * Decimal("1.25")))
            + writes_12h
            * Decimal(route.get("cache_write_12h_per_million", input_rate * Decimal("2.5")))
            + outgoing * Decimal(route["output_per_million"])
        )
        / Decimal(1000000)
    )
