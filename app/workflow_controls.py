"""Owner controls over existing workflows, queue admission and pilot approvals."""

import uuid

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select

from app.errors import DomainError
from app.models import (
    Approval,
    BudgetReservation,
    CostEntry,
    Job,
    Run,
    TaskConflict,
    TaskDependency,
    TeamTask,
    Workflow,
    WorkflowStage,
)
from app.registry import audit

MESSAGES = {
    "legacy_campaign_requires_new_workflow": (
        "To historyczny pilot ze szczególnymi warunkami zgody.",
        "Utwórz nową kampanię z jego założeń. Nie rozszerzamy dawnych zgód automatycznie.",
    ),
    "campaign_job_integrity_changed": (
        "Dane zadania zmieniły się po przygotowaniu.",
        "Wykonanie zablokowano. Przygotuj ponowienie z aktualnej konfiguracji.",
    ),
    "workflow_recovery_limit": (
        "Wykorzystano limit automatycznej naprawy odpowiedzi.",
        "Przejrzyj raport błędu. System nie ponawia zadania bez końca.",
    ),
    "campaign_deleted_restore_first": (
        "Kampania znajduje się w koszu.",
        "Przywróć ją z kosza, aby przygotować dalszą pracę. Przywrócenie niczego nie uruchamia.",
    ),
    "campaign_delete_requires_stop": (
        "Kampania jest jeszcze aktywna.",
        "Najpierw ją zatrzymaj. Potem możesz przenieść ją do kosza.",
    ),
    "campaign_delete_unsettled": (
        "Zadania lub ich rozliczenia nie są jeszcze zakończone.",
        "Zaczekaj na zakończenie zatrzymywania zadań i sprawdź ewentualne niepewne "
        "koszty w Finansach.",
    ),
    "paid_execution_disabled": (
        "Środowisko nie zezwala jeszcze na wykonanie zadań API.",
        "Po przygotowaniu środowiska wybierz przygotowanie wznowienia. "
        "Kampania pozostanie wstrzymana do Twojego uruchomienia; wymagane zgody nadal obowiązują.",
    ),
    "campaign_owner_approval_required": (
        "Budżet tej kampanii oczekuje na zatwierdzenie.",
        "Otwórz Decyzje i zatwierdź zakres oraz limit kampanii, a następnie wróć tutaj, "
        "aby ją uruchomić. Zakres autonomii jest opisany we wniosku.",
    ),
    "product_evidence_required": (
        "Ocena produktu wymaga dodatkowych dowodów.",
        "Sprawdź wymagania QA. Niepotwierdzony test fizyczny lub wizualny wymaga dowodów, "
        "a nie kolejnej wersji pliku.",
    ),
    "product_revision_no_progress": (
        "Poprawka nie zmieniła projektu produktu.",
        "Przejrzyj raport QA i wybierz inną koncepcję lub technologię w zatwierdzonym zakresie.",
    ),
    "research_price_evidence_required": (
        "Brakuje aktualnych, porównywalnych danych cenowych.",
        "Uzupełnij źródła z cenami alternatyw i jawną walutą. Oferta nie otrzyma domyślnej ceny.",
    ),
    "new_evidence_required": (
        "Agenci wskazali brak nowych dowodów.",
        "Uzupełnij źródła w Research. Kolejna ocena wymaga zmiany pakietu dowodowego.",
    ),
    "team_rejected": (
        "Obie niezależne oceny zalecają rezygnację.",
        "Przejrzyj uzasadnienia. Ponowienie techniczne nie może zmieniać tej decyzji.",
    ),
    "retry_has_executed_dependents": (
        "Na tym wyniku oparto już kolejne wykonane zadania.",
        "Nie można podmienić go bez unieważnienia zależnych wyników. Zachowano historię.",
    ),
    "stage_failed": (
        "Etap zakończył się błędem technicznym.",
        "Sprawdź błąd etapu. Dostępne ponowienie zachowa poprawne wyniki i koszty.",
    ),
    "task_failed": (
        "Zadanie agenta zakończyło się błędem.",
        "Sprawdź wynik zadania i wybierz dostępne ponowienie lub przejdź do decyzji.",
    ),
    "product_tool_unavailable": (
        "Brakuje wymaganego narzędzia produkcyjnego.",
        "Sprawdź dostępność narzędzi w konfiguracji. Nie symulujemy wykonania.",
    ),
    "product_generation_failed": (
        "Narzędzie nie ukończyło generowania plików.",
        "Sprawdź raport etapu i dostępność narzędzi przed przygotowaniem ponowienia.",
    ),
    "invalid_structured_output": (
        "Odpowiedź modelu nie spełnia kontraktu.",
        "Przejrzyj szczegóły. Ponowienie wymaga limitu i, dla API, odpowiedniej zgody.",
    ),
    "workflow_has_active_jobs": (
        "Pozostałe zadania jeszcze się nie zakończyły.",
        "Zaczekaj na ich zakończenie przed przygotowaniem kolejnej próby.",
    ),
    "workflow_deadline": (
        "Upłynął termin kampanii.",
        "Utwórz nową kampanię z zapisanych założeń. Zgody i budżet nie są przedłużane.",
    ),
    "owner_budget_approval_required": (
        "Brakuje zgody na budżet i zakres.",
        "Otwórz Decyzje, zatwierdź aktualny zakres, a następnie uruchom kampanię.",
    ),
    "pilot_quality_failed": (
        "Kontrola jakości była negatywna.",
        "Przygotuj ponowną ocenę, jeśli pozwala plan. Stary raport pozostanie w historii.",
    ),
    "pilot_reviewer_veto": (
        "Niezależny recenzent odrzucił produkt.",
        "Przejrzyj ocenę i popraw założenia nowej kampanii. Wznowienie nie może omijać weta.",
    ),
    "pilot_more_research_required": (
        "Analizy nie uzasadniły produkcji.",
        "Przejrzyj wyniki, uzupełnij źródła w Research i przygotuj nową kampanię.",
    ),
    "pilot_insufficient_evidence": (
        "Zebrano zbyt mało dowodów.",
        "Uzupełnij źródła w Research, a następnie przygotuj nową kampanię.",
    ),
    "no_affordable_route": (
        "Wejście, model lub koszt nie mieści się w zatwierdzonych limitach.",
        "Przygotuj kontynuację lub sprawdź konfigurację modeli. Limity nie są zwiększane.",
    ),
    "invalid_role_input": (
        "Dane etapu nie pasują do kontraktu agenta.",
        "Sprawdź szczegóły etapu. Po poprawieniu przyczyny użyj dostępnej kontynuacji.",
    ),
    "workflow_step_limit": (
        "Wyczerpano limit zadań.",
        "Zachowaj wyniki i utwórz nową kampanię. Ponowienie nie resetuje licznika.",
    ),
    "workflow_budget_exceeded": (
        "Wyczerpano budżet kampanii.",
        "Sprawdź Finanse. Nowy zakres wymaga osobnego budżetu i zgody.",
    ),
    "workflow_cost_uncertain": (
        "Koszt jednego z wywołań jest niepewny.",
        "Sprawdź rozliczenie w Finansach. Nie ponawiaj wywołania przed uzgodnieniem kosztu.",
    ),
    "pilot_quote_expired": (
        "Wygasła wycena kampanii.",
        "Nie używaj starej zgody. Nowy plan wymaga aktualnej wyceny i akceptacji.",
    ),
    "runtime_fx_expired": (
        "Wygasł kurs użyty do wyceny.",
        "Zaktualizuj zatwierdzoną konfigurację finansową i przygotuj aktualną wycenę.",
    ),
    "model_routes_disabled": (
        "Trasy modeli są wyłączone.",
        "Sprawdź konfigurację modeli. Aktywacja nie zastępuje zgody na wydatki.",
    ),
    "model_configuration_requires_review": (
        "Konfiguracja modeli nie odpowiada wycenie.",
        "Sprawdź modele, limity i ważność cen w konfiguracji.",
    ),
    "live_worker_not_ready": (
        "Worker nie zgłasza gotowości do kampanii API.",
        "Sprawdź stan infrastruktury w konfiguracji. Nie uruchamiamy zastępczych modeli.",
    ),
    "openai_key_not_loaded": (
        "Brak klucza API w środowisku.",
        "Uzupełnij lokalny sekret w konfiguracji; nie wpisuj go w opis kampanii.",
    ),
    "paid_runtime_disabled": (
        "Środowisko blokuje płatne wywołania.",
        "Możesz uruchomić test. Kampania API wymaga gotowego środowiska i osobnej zgody.",
    ),
    "retry_budget_unsettled": (
        "Nie uzgodniono kosztów poprzedniej próby.",
        "Przejrzyj rozliczenia w Finansach przed kolejnym zadaniem.",
    ),
    "retry_not_supported": (
        "Tego etapu nie można bezpiecznie ponowić w tym zakresie.",
        "Przejrzyj wyniki. Możesz utworzyć nową kampanię bez usuwania historii.",
    ),
}


def problem(code):
    title, solution = MESSAGES.get(
        code,
        (
            "Kampania wymaga sprawdzenia przed dalszą pracą.",
            "Sprawdź wynik etapu i dostępne decyzje. Nie ponawiaj bez uzgodnienia kosztu.",
        ),
    )
    return {"code": code, "title": title, "solution": solution}


def jobs_for(session, workflow):
    return session.scalars(
        select(Job).where(Job.execution_snapshot["workflow_id"].astext == str(workflow.id))
    ).all()


def deletion_guard(session, workflow):
    if workflow.status not in {"completed", "stopped", "failed", "expired", "rejected"}:
        raise DomainError("campaign_delete_requires_stop", 409)
    jobs = jobs_for(session, workflow)
    if any(job.status not in {"succeeded", "failed"} for job in jobs) or session.scalar(
        select(BudgetReservation.job_id)
        .where(
            BudgetReservation.job_id.in_([job.id for job in jobs]),
            BudgetReservation.status.in_(["held", "uncertain"]),
        )
        .limit(1)
    ):
        raise DomainError("campaign_delete_unsettled", 409)


def settled_costs(session, jobs, provider):
    """One reconciliation gate for explicit retry and controller recovery."""
    costs = session.execute(
        select(Run, CostEntry)
        .outerjoin(CostEntry, CostEntry.run_id == Run.id)
        .where(Run.job_id.in_([j.id for j in jobs]))
    ).all()
    if any(
        not c or c.state not in {"known", "reconciled"} or c.amount is None or r.status == "running"
        for r, c in costs
    ):
        raise DomainError("retry_budget_unsettled", 403)
    if session.scalar(
        select(BudgetReservation.run_id)
        .where(
            BudgetReservation.job_id.in_([j.id for j in jobs]),
            BudgetReservation.status.in_(["held", "uncertain"]),
        )
        .limit(1)
    ):
        raise DomainError("retry_budget_unsettled", 403)
    if provider == "mock" and any(c.amount != 0 for _, c in costs):
        raise DomainError("retry_budget_unsettled", 403)
    return costs


def repairable_response(config, task, job):
    return bool(
        config
        and config.autonomous
        and task
        and job.error_code
        in {
            "invalid_structured_output",
            "campaign_reflection_evidence_not_in_context",
            "campaign_reflection_coverage_required",
            "lesson_evidence_not_in_host_context",
        }
        and task.specification.get("recovery_attempts", 0) < config.max_recovery_attempts
    )


def retry_guard(session, workflow, job, *, automatic=False):
    if workflow.provider not in {"mock", "openai"}:
        raise DomainError("retry_not_supported", 403)
    if workflow.status not in {"failed", "waiting_approval", "paused", "stopped"} and not (
        automatic and workflow.status == "running"
    ):
        raise DomainError("retry_not_supported", 409)
    jobs = jobs_for(session, workflow)
    if len(jobs) >= workflow.max_steps:
        raise DomainError("workflow_step_limit", 403)
    if (
        job.status != "failed"
        or (job.cancel_requested and job.error_code != "workflow_stopped")
        or job.error_code in {"approval_rejected", "approval_expired"}
        or (job.execution_snapshot or {}).get("route", {}).get("provider") != workflow.provider
    ):
        raise DomainError("retry_not_supported", 409)
    if job.kind != "agent.execute" or job.execution_snapshot.get("workflow_id") != str(workflow.id):
        raise DomainError("retry_not_supported", 409)
    if job.execution_snapshot.get("evaluation") or job.execution_snapshot.get("change_pilot"):
        raise DomainError("retry_not_supported", 403)
    if workflow.brief.get("orchestration") != "adaptive" and workflow.brief.get(
        "change_version_id"
    ):
        raise DomainError("retry_not_supported", 403)
    if any(
        j.status == "running"
        or (
            not automatic
            and workflow.status != "paused"
            and j.status in {"queued", "retrying", "waiting_approval"}
        )
        for j in jobs
    ):
        raise DomainError("workflow_has_active_jobs", 409)
    costs = settled_costs(session, jobs, workflow.provider)
    from decimal import Decimal

    if sum((c.amount for _, c in costs), Decimal("0")) > workflow.max_cost_usd:
        raise DomainError("workflow_budget_exceeded", 403)
    task = session.scalar(select(TeamTask).where(TeamTask.job_id == job.id))
    if task:
        from app.campaign_policy import autonomous_policy

        config = autonomous_policy(session, workflow)
        if (
            automatic
            and config
            and task.specification.get("recovery_attempts", 0) >= config.max_recovery_attempts
        ):
            raise DomainError("workflow_recovery_limit", 403)
        descendants, frontier = set(), {task.id}
        while frontier:
            found = (
                set(
                    session.scalars(
                        select(TaskDependency.task_id).where(
                            TaskDependency.depends_on_id.in_(frontier)
                        )
                    )
                )
                - descendants
            )
            descendants.update(found)
            frontier = found
        if descendants and session.scalar(
            select(TeamTask.id)
            .where(TeamTask.id.in_(descendants), TeamTask.job_id.is_not(None))
            .limit(1)
        ):
            raise DomainError("retry_has_executed_dependents", 403)
    resume_guard(session, workflow)
    gate = session.get(Approval, workflow.gate_approval_id) if workflow.gate_approval_id else None
    if (
        gate
        and gate.status == "pending"
        and (
            gate.kind != "collaboration_resolution"
            or not gate.payload.get("reason", "").startswith("task_failed:")
        )
    ):
        raise DomainError("retry_not_supported", 403)


def resume_guard(session, workflow):
    if workflow.brief.get("dashboard_deleted_at"):
        raise DomainError("campaign_deleted_restore_first", 409)
    if workflow.deadline <= session.scalar(select(func.now())):
        raise DomainError("workflow_deadline", 403)
    if workflow.error_code == "new_evidence_required":
        from app.collaboration import evidence_fingerprint

        conflicts = session.scalars(
            select(TaskConflict).where(
                TaskConflict.workflow_id == workflow.id, TaskConflict.status == "open"
            )
        ).all()
        baselines = [conflict.state.get("evidence_hash") for conflict in conflicts]
        baselines.extend(
            task.specification["awaiting_evidence_hash"]
            for task in session.scalars(
                select(TeamTask).where(
                    TeamTask.workflow_id == workflow.id, TeamTask.status == "pending"
                )
            )
            if task.specification.get("awaiting_evidence_hash")
        )
        if not baselines or evidence_fingerprint(session, workflow) in baselines:
            raise DomainError("new_evidence_required", 409)
    if workflow.brief.get("pilot_profile"):
        from app.pilot_campaign import check_plan

        check_plan(session, workflow)
    from app.campaign_policy import check_scope, for_workflow, portfolio

    campaign_id = for_workflow(session, workflow.id)
    if campaign_id:
        check_scope(session, portfolio(session, campaign_id))


def controller_ready(session, workflow):
    if (
        workflow.status not in {"failed", "stopped"}
        or not (
            (
                workflow.status == "stopped"
                and not workflow.error_code
                and workflow.brief.get("owner_stopped_at")
            )
            or workflow.error_code
            in {
                "no_affordable_route",
                "invalid_role_input",
                "controller_execution_failed",
                "required_team_role_unavailable",
                "task_graph_blocked",
                "paid_execution_disabled",
            }
        )
        or workflow.deadline <= session.scalar(select(func.now()))
    ):
        return False
    try:
        resume_guard(session, workflow)
    except DomainError:
        return False
    jobs = jobs_for(session, workflow)
    if workflow.error_code == "paid_execution_disabled" and jobs:
        # This recovery covers admission rejected before a job existed, not paid retries.
        return False
    current_ids = set(
        session.scalars(
            select(WorkflowStage.job_id).where(WorkflowStage.workflow_id == workflow.id)
        )
    )
    if len(jobs) >= workflow.max_steps or any(
        j.status != "succeeded" if j.id in current_ids else j.status not in {"succeeded", "failed"}
        for j in jobs
    ):
        return False
    try:
        settled_costs(session, jobs, workflow.provider)
    except DomainError:
        return False
    return True


def state(session, workflow, settings):
    now = session.scalar(select(func.now()))
    actions, blockers = [], []
    history = [
        {
            "id": str(job.id),
            "stage": (job.execution_snapshot or {}).get("stage"),
            "status": job.status,
            "error_code": job.error_code,
            "created_at": job.created_at,
            "attempts": job.attempts,
        }
        for job in sorted(jobs_for(session, workflow), key=lambda row: row.created_at)
    ]
    rows = session.execute(
        select(WorkflowStage, Job)
        .join(Job, WorkflowStage.job_id == Job.id)
        .where(WorkflowStage.workflow_id == workflow.id)
    ).all()
    terminal = workflow.status in {"completed", "stopped", "failed", "expired", "rejected"}
    if workflow.brief.get("dashboard_deleted_at"):
        return {
            "actions": [{"action": "restore", "label": "Przywróć kampanię"}],
            "blockers": [],
            "pending_decisions": 0,
            "history": history,
        }
    if terminal:
        try:
            deletion_guard(session, workflow)
        except DomainError as exc:
            blockers.append(problem(exc.code))
        else:
            actions.append({"action": "delete", "label": "Usuń kampanię"})
    if workflow.status == "completed":
        return {
            "actions": actions,
            "blockers": blockers,
            "pending_decisions": 0,
            "history": history,
        }
    if (
        not workflow.brief.get("autonomous")
        and not workflow.brief.get("pilot_profile")
        and workflow.status in {"paused", "failed", "stopped"}
        and workflow.deadline > now
    ):
        actions.append({"action": "authorize_campaign", "label": "Przygotuj autonomiczny przebieg"})
    if not terminal:
        actions.append({"action": "stop", "label": "Zatrzymaj"})
    if workflow.status == "running":
        actions.append({"action": "pause", "label": "Wstrzymaj"})
    if workflow.deadline <= now and workflow.status != "completed":
        blockers.append(problem("workflow_deadline"))
        from app.pilot_campaign import KEY

        if (
            workflow.brief.get("pilot_profile")
            and not workflow.brief.get("pilot_started_at")
            and workflow.idempotency_key == KEY
        ):
            actions.append({"action": "refresh_plan", "label": "Odśwież plan · nowa zgoda"})
    elif workflow.brief.get("pilot_profile") and not workflow.brief.get("recovery"):
        from app.pilot_campaign import preview

        try:
            pilot = preview(session, settings)
        except DomainError as exc:
            return {
                "actions": actions,
                "blockers": [problem(exc.code)],
                "pending_decisions": 0,
                "history": history,
            }
        if pilot["workflow_id"] == str(workflow.id):
            blockers.extend(problem(code) for code in pilot["blockers"])
            if pilot["can_start"]:
                actions.append(
                    {
                        "action": "resume",
                        "label": "Uruchom kontynuację"
                        if workflow.brief.get("pilot_resume")
                        else "Uruchom kampanię API",
                    }
                )
            marker = workflow.brief.get("pilot_resume") or {}
            if not workflow.brief.get("pilot_started_at") and any(
                "expired" in code or "changed" in code for code in pilot["blockers"]
            ):
                actions.append({"action": "refresh_plan", "label": "Odśwież plan · nowa zgoda"})
            code = workflow.error_code
            resumable = workflow.brief.get("orchestration") != "adaptive" and (
                (code == "invalid_role_input")
                or (code == "stage_failed" and not workflow.brief.get("pilot_product_retry"))
                or (
                    code == "pilot_quality_failed" and not workflow.brief.get("pilot_quality_retry")
                )
                or (
                    code == "no_affordable_route"
                    and not workflow.brief.get("pilot_marketing_resume")
                )
            )
            if (
                workflow.status in {"failed", "stopped"}
                and resumable
                and (not marker or marker.get("resumed_at"))
                and not (set(pilot["blockers"]) - {"owner_budget_approval_required"})
            ):
                actions.append(
                    {"action": "prepare_resume", "label": "Przygotuj kontynuację · nowa zgoda"}
                )
        if (
            workflow.status == "paused"
            and not blockers
            and not any(a["action"] == "resume" for a in actions)
        ):
            actions.append({"action": "resume", "label": "Wznów"})
    elif workflow.status == "paused":
        try:
            resume_guard(session, workflow)
        except DomainError as exc:
            blockers.append(problem(exc.code))
        else:
            actions.append({"action": "resume", "label": "Wznów" if rows else "Uruchom kampanię"})
    if controller_ready(session, workflow):
        actions.append({"action": "prepare_controller", "label": "Przygotuj wznowienie od blokady"})
    if workflow.error_code and workflow.status in {"failed", "stopped", "waiting_approval"}:
        blockers.append(problem(workflow.error_code.split(":")[0]))
    diagnostic_labels = {
        "no_enabled_route": "Brak aktywnej trasy dla roli, providera i trudności zadania.",
        "input_limit": "Pakiet wejściowy przekracza limit kontekstu.",
        "cost_limit": "Rezerwacja przekracza zatwierdzony limit zadania.",
        "price_expired": "Wycena modelu wygasła.",
        "profile": "Trasy nie pasują do zatwierdzonego profilu.",
        "capabilities": "Brakuje wymaganych kompetencji lub możliwości modelu.",
        "quality": "Nie osiągnięto wymaganego progu jakości.",
        "vision_quote": "Brakuje ważnej wyceny analizy obrazów.",
    }
    if workflow.error_code == "no_affordable_route":
        diagnostics = workflow.brief.get("execution_blocker", {})
        for reason in diagnostics.get("rejections", {}):
            blockers.append(
                {
                    "code": "route_" + reason,
                    "title": diagnostic_labels.get(reason, "Trasa nie spełnia wymagań."),
                    "solution": "Sprawdź konfigurację i zakres zadania. Nie zwiększono limitów.",
                }
            )
    if workflow.deadline > now:
        from app.campaign_policy import autonomous_policy

        try:
            autonomous = autonomous_policy(session, workflow)
        except DomainError:
            autonomous = None
        for stage, job in rows:
            if job.status != "failed":
                continue
            try:
                retry_guard(session, workflow, job)
            except DomainError as exc:
                if job.error_code:
                    blockers.append(problem(job.error_code))
                blockers.append(problem(exc.code))
            else:
                task = session.scalar(select(TeamTask).where(TeamTask.job_id == job.id))
                if repairable_response(autonomous, task, job) and not task.processed:
                    # The normal Start action will perform this already-authorized repair.
                    continue
                if job.error_code:
                    blockers.append(problem(job.error_code))
                actions.append(
                    {
                        "action": "retry",
                        "label": "Ponów nieudany etap",
                        "job_id": str(job.id),
                        "stage": stage.stage,
                    }
                )
    pending = session.scalars(
        select(Approval).where(
            Approval.status == "pending",
            Approval.expires_at > now,
            (Approval.payload["workflow_id"].astext == str(workflow.id))
            | (Approval.payload["resume"]["workflow_id"].astext == str(workflow.id))
            | (Approval.job_id.in_([job.id for _, job in rows]))
            | (Approval.payload["id"].astext == workflow.brief.get("research_portfolio_id", "")),
        )
    ).all()
    if pending:
        actions.append({"action": "decisions", "label": "Przejdź do decyzji"})
        if not blockers:
            blockers.append(
                {
                    "code": "decision_required",
                    "title": "Kampania oczekuje na decyzję właściciela.",
                    "solution": "Otwórz Decyzje i sprawdź zakres wymaganej zgody.",
                }
            )
    return {
        "actions": actions,
        "blockers": list({p["code"]: p for p in blockers}.values()),
        "pending_decisions": len(pending),
        "history": history,
    }


class RetryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    failed_job_id: uuid.UUID


def retry(session, workflow, old, settings, *, automatic=False):
    if workflow.deadline <= session.scalar(select(func.now())):
        raise DomainError("workflow_deadline", 403)
    retry_guard(session, workflow, old, automatic=automatic)
    stage = session.scalar(
        select(WorkflowStage)
        .where(WorkflowStage.workflow_id == workflow.id, WorkflowStage.job_id == old.id)
        .with_for_update()
    )
    if not stage:
        raise DomainError("retry_stage_changed", 409)
    if workflow.brief.get("orchestration") != "adaptive":
        from app.agent_schemas import AgentJobCreate
        from app.execution import enqueue_agent

        route = old.execution_snapshot["route"]
        if stage.stage == "product":
            gate = (
                session.get(Approval, workflow.gate_approval_id)
                if workflow.gate_approval_id
                else None
            )
            if (
                not gate
                or gate.kind != "workflow_product"
                or gate.status != "approved"
                or gate.expires_at <= session.scalar(select(func.now()))
            ):
                raise DomainError("product_approval_required", 403)
        request = AgentJobCreate(
            agent_id=old.agent_id,
            provider=workflow.provider,
            text=old.payload["text"],
            complexity=route.get("decision", {}).get("requested_complexity", route["complexity"]),
            max_cost_usd=next(
                (
                    step["upper_per_job_usd"]
                    for step in workflow.brief.get("pilot_plan", {})
                    .get("quote", {})
                    .get("steps", [])
                    if step["phase"] == stage.stage
                ),
                route["reservation_usd"],
            ),
            max_input_tokens=route["max_input_tokens"],
            max_output_tokens=route["max_output_tokens"],
            max_attempts=1,
            workflow_id=str(workflow.id),
            stage=stage.stage,
            timeout_seconds=float(old.timeout_seconds),
        )
        job, _ = enqueue_agent(
            session,
            request,
            f"owner-retry:{workflow.id}:{old.id}",
            settings,
            authorized_pilot=bool(workflow.brief.get("pilot_profile")),
        )
        stage.job_id = job.id
        workflow.status, workflow.error_code = "paused", None
        workflow.brief = {**workflow.brief, "recovery": {"previous_job_id": str(old.id)}}
        audit(
            session,
            "workflow.stage_retry_prepared",
            workflow.id,
            actor="owner",
            details={"old_job_id": str(old.id), "new_job_id": str(job.id), "stage": stage.stage},
        )
        return {"workflow_id": str(workflow.id), "job_id": str(job.id), "status": "paused"}
    from app.collaboration import admit, product_gate

    task = session.scalar(
        select(TeamTask)
        .where(TeamTask.workflow_id == workflow.id, TeamTask.job_id == old.id)
        .with_for_update()
    )
    if not task:
        raise DomainError("retry_not_supported", 409)
    from app.campaign_policy import autonomous_policy

    config = autonomous_policy(session, workflow)
    if automatic and not config:
        raise DomainError("workflow_recovery_limit", 403)
    if task.kind == "creation" and not config:
        gate = session.scalar(
            select(Approval)
            .where(
                Approval.kind == "workflow_product",
                Approval.status == "approved",
                Approval.expires_at > func.now(),
                Approval.payload["workflow_id"].astext == str(workflow.id),
            )
            .order_by(Approval.created_at.desc())
            .limit(1)
        )
        if not gate or (
            not workflow.brief.get("stage_policy")
            and str(task.id) not in gate.payload.get("creation_tasks", [])
        ):
            raise DomainError("product_approval_required", 403)
    gate = session.get(Approval, workflow.gate_approval_id) if workflow.gate_approval_id else None
    if gate and gate.status == "pending":
        gate.status, gate.reason, gate.decided_at = (
            "expired",
            "Zastąpiono jawnym ponowieniem błędu technicznego przez właściciela",
            session.scalar(select(func.now())),
        )
    workflow.status, workflow.error_code, workflow.gate_approval_id = (
        "running" if automatic else "paused",
        None,
        None,
    )
    workflow.brief = {**workflow.brief, "recovery": {"previous_job_id": str(old.id)}}
    task.job_id, task.status, task.processed, task.accepted = None, "pending", False, False
    last_run = session.scalar(
        select(Run).where(Run.job_id == old.id).order_by(Run.attempt.desc()).limit(1)
    )
    task.specification = {
        **task.specification,
        "recovery_attempts": task.specification.get("recovery_attempts", 0) + int(automatic),
        "recovery_feedback": {
            "failed_job_id": str(old.id),
            "error_code": old.error_code,
            "provider_diagnostics": (last_run.usage or {}).get("provider_diagnostics", {})
            if last_run
            else {},
            "instruction": (
                "Correct the response contract violation; do not invent evidence or widen scope."
            ),
        },
    }
    if task.kind == "creation":
        if not product_gate(session, workflow, task):
            raise DomainError("product_approval_required", 403)
    admit(session, workflow, task, settings, retry_of=old.id)
    audit(
        session,
        "workflow.stage_retry_prepared",
        workflow.id,
        actor="worker" if automatic else "owner",
        details={"old_job_id": str(old.id), "new_job_id": str(task.job_id), "stage": task.key},
    )
    return {
        "workflow_id": str(workflow.id),
        "job_id": str(task.job_id),
        "status": workflow.status,
        "notice": "Naprawa w zatwierdzonym zakresie."
        if automatic
        else "Ponowienie przygotowane; wymagany osobny start kampanii.",
    }


def router(factory, settings, owner):
    api = APIRouter()

    @api.post("/workflows/{workflow_id}/autonomy", dependencies=[Depends(owner)])
    def authorize_campaign(workflow_id: uuid.UUID):
        from app.workflows import prepare_autonomy

        with factory.begin() as session:
            workflow = session.scalar(
                select(Workflow).where(Workflow.id == workflow_id).with_for_update()
            )
            if workflow is None:
                raise DomainError("workflow_not_found", 404)
            if workflow.brief.get("dashboard_deleted_at") or workflow.status not in {
                "paused",
                "failed",
                "stopped",
            }:
                raise DomainError("retry_not_supported", 409)
            prepare_autonomy(session, workflow)
            return {"workflow_id": str(workflow.id), "status": workflow.status}

    @api.delete("/workflows/{workflow_id}", dependencies=[Depends(owner)])
    def remove_workflow(workflow_id: uuid.UUID):
        with factory.begin() as session:
            workflow = session.scalar(
                select(Workflow).where(Workflow.id == workflow_id).with_for_update()
            )
            if workflow is None:
                raise DomainError("workflow_not_found", 404)
            if not workflow.brief.get("dashboard_deleted_at"):
                deletion_guard(session, workflow)
                workflow.brief = {
                    **workflow.brief,
                    "dashboard_deleted_at": session.scalar(select(func.now())).isoformat(),
                }
                audit(session, "workflow.deleted", workflow.id, actor="owner")
            return {"workflow_id": str(workflow.id), "deleted": True}

    @api.post("/workflows/{workflow_id}/restore", dependencies=[Depends(owner)])
    def restore_workflow(workflow_id: uuid.UUID):
        with factory.begin() as session:
            workflow = session.scalar(
                select(Workflow).where(Workflow.id == workflow_id).with_for_update()
            )
            if workflow is None:
                raise DomainError("workflow_not_found", 404)
            if workflow.brief.get("dashboard_deleted_at"):
                workflow.brief = {
                    k: v for k, v in workflow.brief.items() if k != "dashboard_deleted_at"
                }
                audit(session, "workflow.restored", workflow.id, actor="owner")
            return {"workflow_id": str(workflow.id), "deleted": False}

    @api.get("/workflows/{workflow_id}/actions")
    def actions(workflow_id: uuid.UUID):
        with factory() as session:
            workflow = session.get(Workflow, workflow_id)
            if not workflow:
                raise DomainError("workflow_not_found", 404)
            return state(session, workflow, settings)

    @api.post("/workflows/{workflow_id}/retry", dependencies=[Depends(owner)])
    def prepare_retry(workflow_id: uuid.UUID, request: RetryRequest):
        with factory.begin() as session:
            workflow = session.scalar(
                select(Workflow).where(Workflow.id == workflow_id).with_for_update()
            )
            old = session.get(Job, request.failed_job_id)
            if not workflow or not old:
                raise DomainError("workflow_or_job_not_found", 404)
            return retry(session, workflow, old, settings)

    @api.post("/workflows/{workflow_id}/continue", dependencies=[Depends(owner)])
    def prepare_controller(workflow_id: uuid.UUID):
        with factory.begin() as session:
            workflow = session.scalar(
                select(Workflow).where(Workflow.id == workflow_id).with_for_update()
            )
            if not workflow or not controller_ready(session, workflow):
                raise DomainError("retry_not_supported", 403)
            audit(
                session,
                "workflow.continuation_prepared",
                workflow.id,
                actor="owner",
                details={"previous_error": workflow.error_code},
            )
            workflow.status, workflow.error_code = "paused", None
            workflow.brief = {**workflow.brief, "recovery": {"controller": True}}
            return {"status": "paused", "workflow_id": str(workflow.id)}

    return api
