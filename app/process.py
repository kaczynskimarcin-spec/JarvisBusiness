"""One fixed campaign process: niches -> comparison -> finance -> two assessments -> order ->
product -> quality -> acceptance.

`next_stages` is the whole workflow. The host alone decides what runs next; an agent answers one
bounded step and can stop the campaign only with a hard blocker (need, rights, safety,
feasibility). Missing payment or price evidence is a recorded risk. Publication is not a step
here: the owner decides about it separately.
"""

import copy
import json
import uuid
from dataclasses import dataclass, field, replace
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import func, select

from app import niche_search
from app.agent_schemas import AgentJobCreate
from app.design_geometry import described
from app.errors import DomainError
from app.models import (
    Agent,
    AgentMessage,
    Approval,
    BudgetAccount,
    BudgetReservation,
    CostEntry,
    Job,
    ResearchPortfolio,
    Run,
    SharedExperience,
    TaskDependency,
    TeamTask,
    Workflow,
    WorkflowStage,
)
from app.process_contracts import MessageProposal
from app.registry import audit, get_agent
from app.research import normalize
from app.role_inputs import INPUT_CONTRACTS
from app.team_memory import execution_measurement, experiences, remember
from app.tools import calculate_finance, performance_metrics

PROCESS = "process"
TERMINAL = {"succeeded", "failed"}
# The work ran out of attempts; every other outcome code is a considered decision to stop.
UNFINISHED = {"product_revision_limit", "visual_review_not_available"}
# Host bookkeeping that would only cost tokens in an agent's input.
INTERNAL_BRIEF = {
    "candidates",
    "closing",
    "economics",
    "execution_blocker",
    "experiment_plan",
    "experiment_plan_hash",
    "feedback",
    "generation",
    "open_issues",
    "reference_queries",
    "owner_stopped_at",
    "performance",
    "product_order",
    "recovery",
    "rejected_niches",
    "research_comparison",
    "research_economics",
    "research_evidence_ids",
    "search",
    "team_review",
}
MARKET_MATERIAL = (
    "sources",
    "research",
    "finance",
    "financial_analysis",
    "market_intelligence",
)


@dataclass(frozen=True)
class Stage:
    key: str
    role: str
    kind: str
    goal: str
    complexity: int = 2
    phase: str = "work"
    after: tuple = ()
    revision: int = 0
    extra: dict = field(default_factory=dict)


NICHES = Stage(
    "niches",
    "market_research",
    "research",
    "Name 4 or 5 clearly different, narrow digital-product niches that fit the brief. Return one "
    "finding per niche. Start from the buyer, not from the object: a clear group of people who "
    "already spend money on such things for themselves or as a gift. Say in customer who they are "
    "and on what occasion they buy, and in opportunity why they would pay for this one although "
    "many free files exist. Leave out things that anybody can download for free in the same "
    "quality. The niche field is the phrase this buyer would type into a shop: 2 to 4 "
    "common English words, no brand names. Set category to the matching product type. No sources "
    "exist yet, so cite none and set selected_niche to null: the host now searches public "
    "sources for every niche you name.",
)
RESEARCH = Stage(
    "research",
    "market_research",
    "research",
    "Compare the niches in coordination.candidates using only the supplied sources. Return one "
    "finding per niche, best first: the need, competition, visible prices, any sign that people "
    "pay, and what is unknown. Fill purchase for every niche as a critical shopper: who buys it "
    "and when, a plausible price (an assumption unless a source shows it), the best free or cheap "
    "alternative, and what this buyer would really pay for. against_free compares the product "
    "itself with that alternative through the eyes of this buyer; missing proof belongs in "
    "unknowns and does not lower it. Use same_or_worse when the free one does the same job and "
    "looks as good to this buyer. Set selected_niche to the niche "
    "with the strongest purchase case for one small, original product that "
    "coordination.production can make. In evidence_ids cite only sources "
    "that describe this very need or an existing solution to it; the later steps see nothing "
    "else. Leave out sources that only share a word with the niche. The searched sites cover few "
    "subjects: a source strengthens a case, a missing one is a risk to name in unknowns and "
    "not a reason to prefer another niche. Use null when nobody would pay in any of these niches.",
)
FINANCE = Stage(
    "finance",
    "financial_analyst",
    "finance",
    "Prepare one cautious financial scenario for the selected niche. When the host calculation "
    "lacks inputs, fill assumed_economics with plausible conservative values, starting from "
    "purchase.price_usd in research.findings, and explain them in "
    "rationale; the host marks them as assumptions and calculates the result. This is a scenario, "
    "not a finding about the market. List what would change the conclusion in risks.",
)
ASSESSMENT = (
    "Independently decide whether the team may make a small private prototype for this niche. "
    "Use only the supplied package. The financial figures may be assumptions; treat them as such. "
    "Test the purchase case in research yourself: would this buyer pay although the free "
    "alternative exists? Put what weakens it in risks, so that the order can answer it. "
    "Record missing or weak market evidence in risks. Use hard_blockers only for a proven lack of "
    "need, rights, safety or feasibility problem."
)
MANAGER = Stage(
    "manager", "manager", "assessment", ASSESSMENT, 3, "initial_assessment", ("research", "finance")
)
REVIEWER = replace(MANAGER, key="reviewer", role="independent_reviewer")
FITS = (
    "For a solid, checks.fits is required: name each real object the part must take or fit into, "
    "with its common real size, so that the host can measure the finished file. When no source "
    "gives a size, choose a usual one and name it as a design assumption: that is expected and is "
    "not invented evidence, so never order a document instead of the part. Kinds: "
    "through_hole, a round object passes through; blind_hole, a round object such as a pin or a "
    "lid goes in from one end; slot, a flat object or an edge goes between two walls; peg, a "
    "round end of the part goes into an opening of this size; tab, the part has this thickness. "
    "size_mm is the size of the "
    "object itself, max_play_mm the allowed looseness (0.4 to 1 for a normal fit) and length_mm "
    "the length over which it is held. Kind stand is for a figure or decorative object that must "
    "stand upright: object is the flat surface and size_mm the smallest base width. "
    "Every hole for a screw, pin or cord is such a function too, also one added in answer to a "
    "question, because the host measures only what is in checks.fits. A hole that something must "
    "go through is a through_hole: there the host confirms that both ends stay free. "
    "Never leave a size that decides about use to the Creator."
)
REFERENCES = (
    "Put in reference_queries two different English searches of two plain, common words for "
    "photographs of real, well-made objects that show what the ordered thing must be recognised "
    "as. Use words that stand in the title of such a photograph, never a brand, a character "
    "or a 3D print. "
)
ORDER = Stage(
    "order",
    "manager",
    "planning",
    "Write the product order for the Product Creator in product_order: one small, original "
    "product for the selected niche that coordination.production can make. State the goal, the "
    "customer, the deliverables and 2 to 5 criteria. Order only what production.limits allows, "
    "and make a criterion required only when production.checks can confirm it. Put in "
    "required_text only labels that will appear in the file itself. "
    "Reduce the risks named by both assessments where possible. Leave the design itself to the "
    "Creator. Build the order on the purchase case in research: its buyer is the customer, and "
    "the goal says what this buyer pays for instead of taking the free alternative. "
    "For a solid, add one criterion of dimension aesthetics, "
    "that its form must meet; do not prescribe the form. Its verification is visual when "
    "coordination.visual_review_available is true, otherwise design_review. " + REFERENCES + FITS,
    2,
    "planning",
)
QUESTIONS = Stage(
    "questions",
    "product_creator",
    "planning",
    "Read the Manager's order in generation as the person who must design it. Ask only what you "
    "need to make a part that works: missing, contradictory or impossible sizes and functions, or "
    "a function that checks.fits does not measure. Propose the answer you would choose.",
    2,
    "planning",
    ("order",),
)
FINAL_ORDER = replace(
    ORDER,
    key="order-final",
    goal="The Product Creator read coordination.current_order and asks "
    "coordination.creator_questions. This is the only round. Decide every question and return the "
    "complete final product_order with the answers built in; keep everything else as it was. Say "
    "in reasons what you decided. " + REFERENCES + FITS,
    after=("order", "questions"),
)
ORDERS = {ORDER.key, FINAL_ORDER.key}
PRODUCT = Stage(
    "product",
    "product_creator",
    "creation",
    "Make the ordered product exactly within the supplied order and available production tools. "
    "Original work only; explain use, limits and provenance. When visual_context.reference is "
    "true, the attached pictures are public photographs of other real objects: see how such a "
    "thing is recognised, its proportions and its finish, and reach that level with a form of "
    "your own. Never copy one, and ignore a picture that does not belong to the subject.",
)
REVISION = (
    "Correct the product using every issue in feedback. Keep the order unchanged, change the "
    "design or content that failed, preserve provenance and describe the actual change. "
    "Attached pictures show your previous version from both sides, from the front and close "
    "up: look at them first and compare them with what you intended. feedback.team_review holds "
    "the views of your team on the same pictures; weigh them, keep what already works and refine "
    "this one product. When they do not recognise the form or would not pay for it, rebuild its "
    "shape and proportions: retouching small details is then no answer. Otherwise change only "
    "the places that were named: the host takes every solid node you do not return, and every "
    "form named in keep_forms, unchanged from the previous version."
)
LOOK = Stage(
    "look-manager",
    "manager",
    "assessment",
    "You are the customer in research who meets this product in a shop, not its maker. The "
    "attached pictures show the finished file. Put first in reasons what a stranger who knows "
    "neither its name nor its description would take the pictured thing for. Then hold it against "
    "the well-made paid things of this kind that you know: is it recognised at once, has it a "
    "form of its own, and does it look finished? Judge only what the pictures show: the price "
    "and the demand are assumptions of every private campaign, so missing proof of them is no "
    "reason here. Return proceed when this buyer would gladly buy it as pictured. Correct "
    "dimensions, a passed file check or a nice description are no argument, and plain "
    "but correct is not enough. Otherwise return research_more and add at most three changes to "
    "this same product, the largest visible gain first: overall shape and proportions before small "
    "details, each naming the visible place. In appeal rate the pictured thing from 1 to 10 "
    "against those paid things: 3 is a clumsy hobby piece, 5 plain but clean, 7 worth its price in "
    "a shop, 9 a piece people show to others. The host keeps the version with the highest appeal.",
)
LOOK_USE = replace(
    LOOK,
    key="look-reviewer",
    role="independent_reviewer",
    goal="The team looks at the first version of the product together. The attached pictures show "
    "the finished file and artifact_qa its measurements. Take the side of the person who prints "
    "and uses it every day: what is awkward, weak, hard to print or looks unfinished? Return "
    "proceed only when nothing important is left to improve, otherwise research_more. Put in "
    "reasons at most three concrete changes to this same product, most valuable first, each "
    "naming the visible place.",
)
NOT_FOR_SALE = "Nie do sprzedaży: "  # The panel shows this verdict to the owner.


def is_look(key):
    return key.startswith("look-")


QUALITY = Stage(
    "quality",
    "quality",
    "quality",
    "Check the stored product against its order and every review criterion. product.contents is "
    "read by the host from the stored files; cite it as evidence. Use fail only for a fault you "
    "can point to in the evidence and the Creator can correct in the file, and say exactly what "
    "to change. Use unverifiable for anything nobody here can check, such as opening Excel, "
    "printing or customer tests; it is recorded as a risk and is never a reason for a correction. "
    "functional_fits are the host's own measurements of the ordered functions and decide about "
    "them; pictures decide only about the look. A size stated in "
    "the description or instructions that contradicts the measurements is a fault: name both; "
    "a size rounded by up to 2 mm does not contradict them. The editable source of a sculpture is "
    "design.json, from which the host rebuilds it; its design.scad only opens the finished mesh, "
    "which is intended and never a fault. "
    "Judge an aesthetics criterion by the attached pictures, or by the bodies in the design when "
    "none are attached, never by its rationale: a form that does not give the customer the "
    "ordered reason to choose it is a fault.",
)
ACCEPTANCE = Stage(
    "acceptance",
    "manager",
    "assessment",
    "Make the final decision about the finished private product: does it deliver the order? "
    "Quality has already passed it. Return proceed to accept it, or reject with exact corrections "
    "in reasons when it misses the order. Market uncertainty is a risk for the owner's later "
    "publication decision, not a reason to reject.",
    3,
    "acceptance",
)
LAST_VERSION = (
    "All corrections are used and Quality still reports faults. Judge the last version as it is: "
    "return proceed when it is a useful private result despite them, otherwise reject. Where a "
    "fault contradicts a host measurement in artifact_qa, the measurement is right. Name every "
    "unresolved fault in risks. The campaign ends either way; the owner decides what happens next."
)
PERFORMANCE = Stage(
    "performance",
    "performance",
    "performance",
    "Summarize the observed business metrics; report missing data as missing.",
    1,
)
LEARNING = Stage(
    "learning",
    "learning",
    "learning",
    "Derive lessons only from the supplied history and observed results.",
    3,
    after=("performance",),
)
LEARNING_REVIEW = Stage(
    "learning_review",
    "independent_reviewer",
    "reconciliation",
    "Independently challenge the proposed lessons.",
    3,
    after=("performance", "learning"),
)
# After its result is decided, every autonomous campaign ends with one lesson about itself.
CAMPAIGN_LESSON = replace(
    LEARNING,
    goal="Review the one finished campaign in learning_analysis.campaign_reviews. Say what went "
    "well, what went wrong or was wasted, and why, citing its source jobs. Propose at most two "
    "concrete, measurable changes for the next campaign, or none when the facts do not support "
    "one. There are no sales yet, so conclude only about the work itself, never about demand.",
    phase="initial_learning",
    after=(),
)
CAMPAIGN_LESSON_REVIEW = replace(
    LEARNING_REVIEW,
    goal="Independently check the proposed lessons in learning against learning.campaign_report. "
    "Return proceed only when the recorded facts support them. The owner alone activates a "
    "change; the finished campaign result is not under review.",
    phase="learning_review",
    after=("learning",),
)
CLOSING_PHASES = {CAMPAIGN_LESSON.phase, CAMPAIGN_LESSON_REVIEW.phase}
NICHE_SETS = 3
# Nothing more may be spent, or reasoned about, after these endings.
NO_LESSON = {"workflow_deadline", "workflow_cost_uncertain", "workflow_budget_exceeded"}


class Outcome(Exception):
    """The process has a final result; `code` is None when it completed."""

    def __init__(self, code=None, open_issues=()):
        self.code, self.open_issues = code, list(open_issues)


# --- the workflow -------------------------------------------------------------------------


def next_stages(brief, tasks, results):
    """Everything that may start now, from recorded results only. Raises Outcome at the end."""
    if brief.get("purpose") == "strategy":
        for stage in (PERFORMANCE, LEARNING, LEARNING_REVIEW):
            if stage.key not in results:
                return [stage]
        raise Outcome()

    if not brief.get("selected_niche"):
        if brief["niches"]:  # The owner named the niches: compare exactly these.
            if "research" in results:
                raise Outcome("no_supported_niche")
            return [RESEARCH]
        named = sum(key.startswith("niches") for key in results)
        if named and brief.get("candidates"):  # A set that nobody would pay for is emptied.
            suffix = "" if named == 1 else f"-{named}"
            return [replace(RESEARCH, key="research" + suffix, after=("niches" + suffix,))]
        if named == 0:
            return [NICHES]
        if named >= NICHE_SETS:
            raise Outcome("no_supported_niche")
        goal = NICHES.goal + " The niches in brief.rejected_niches were dropped: already made or "
        goal += (
            "without a buyer who would pay for them. Choose clearly different buyers and objects."
        )
        return [replace(NICHES, key=f"niches-{named + 1}", goal=goal)]

    research = max((key for key in results if key.startswith("research")), default="research")
    if "finance" not in results:
        return [replace(FINANCE, after=(research,))]
    pair = [replace(stage, after=(research, "finance")) for stage in (MANAGER, REVIEWER)]
    missing = [stage for stage in pair if stage.key not in results]
    if missing:
        return missing
    blocker = hard_blocker(results["manager"]) or hard_blocker(results["reviewer"])
    if blocker:
        raise Outcome("blocked_" + blocker)
    if brief.get("purpose") == "research":
        raise Outcome()
    ordered = ("manager", "reviewer")
    if not brief.get("generation"):
        if "order" not in results:
            return [replace(ORDER, after=ordered)]
        if "questions" not in results:
            return [QUESTIONS]
        ordered = ("order",)
        if results["questions"].get("questions"):
            if "order-final" not in results:
                return [FINAL_ORDER]
            ordered = ("order-final",)
    return product_stages(brief, tasks, results, ordered)


def product_stages(brief, tasks, results, ordered):
    """Make, check, correct within the limit, then accept the last version as it is."""
    from app.quality_gate import quality_passed

    products = [task for task in tasks if task.kind == "creation"]
    if not products:
        return [replace(PRODUCT, after=ordered)]
    latest = max(products, key=lambda task: task.revision)
    used, limit = latest.revision, revision_limit(brief)
    if latest.status == "failed":
        # Only a settled design error reaches this point; other failures stop the campaign.
        if used < limit:
            return [correction(used, (latest.key,), {"design_failure_of": str(latest.id)})]
        made = [task for task in products if task.status == "succeeded"]
        if not made:
            raise Outcome("product_revision_limit")
        latest = max(made, key=lambda task: task.revision)
    if used >= limit:
        # The last correction may have spoiled an earlier version: the best looking one stays,
        # and with equal marks the earlier one, because a correction that gained nothing drifts.
        # Without any marks the last one stays.
        def rank(task):
            mark = results.get(look_key(task), {}).get("appeal")
            return (mark, -task.revision) if mark else (0, task.revision)

        judged = [task for task in products if results.get(quality_key(task))]
        sound = [task for task in judged if quality_passed(results[quality_key(task)])]
        usable = [
            task
            for task in judged
            if results[quality_key(task)].get("file_checks", {}).get("passed")
        ]
        seen = set(results) | {task.key for task in tasks if task.status == "failed"}
        waits = brief.get("team_review") and look_key(latest) not in seen
        if latest in judged and not waits and (sound or usable):
            latest = max(sound or usable, key=rank)
    suffix = f"-r{latest.revision}" if latest.revision else ""
    checks = [replace(QUALITY, key="quality" + suffix, revision=latest.revision)]
    first = min(task.revision for task in products if task.status != "failed")
    if brief.get("team_review"):
        # The customer judges every version, also the last one; daily use is judged once.
        looks = [replace(LOOK, key=LOOK.key + suffix, revision=latest.revision)]
        if latest.revision == first and used < limit:
            looks.append(LOOK_USE)
        # A look that failed is only a missing opinion; the product goes on without it.
        lost = {task.key for task in tasks if task.status == "failed"}
        checks += [stage for stage in looks if stage.key not in lost]
    missing = [replace(stage, after=(latest.key,)) for stage in checks if stage.key not in results]
    if missing:
        return missing
    quality, looks = results["quality" + suffix], [stage.key for stage in checks[1:]]
    checked, goal = (latest.key, "quality" + suffix), ACCEPTANCE.goal
    if not quality_passed(quality):
        visual = quality.get("visual_review", {})
        if (
            visual.get("required")
            and visual.get("status") == "not_performed"
            and visual.get("images")
        ):
            raise Outcome("visual_review_not_available")
        if used < limit:
            return [correction(used, (*checked, *looks))]
        goal = LAST_VERSION
    elif used < limit and any(results[key].get("recommendation") != "proceed" for key in looks):
        return [correction(used, (*checked, *looks))]
    acceptance = results.get("acceptance" + suffix)
    if acceptance is None:
        return [
            replace(
                ACCEPTANCE,
                key="acceptance" + suffix,
                goal=goal,
                after=checked,
                revision=latest.revision,
            )
        ]
    blocker = hard_blocker(acceptance)
    if blocker:
        raise Outcome("blocked_" + blocker)
    if acceptance.get("recommendation") == "reject" and used < limit:
        return [correction(used, (*checked, "acceptance" + suffix))]
    views = [results[key] for key in looks if key != LOOK_USE.key]
    issues = open_issues(quality, acceptance, views)
    if issues and any(item.revision > latest.revision for item in products):
        issues[-1] = f"{issues[-1][:240]} [najlepsza wersja: {latest.revision + 1}]"
    raise Outcome(open_issues=issues)


def quality_key(product):
    return f"quality-r{product.revision}" if product.revision else "quality"


def look_key(product):
    return LOOK.key + (f"-r{product.revision}" if product.revision else "")


def open_issues(quality, acceptance, views=()):
    """What the last version still lacks when the corrections are used up."""
    from app.quality_gate import quality_passed

    found = []
    if not quality_passed(quality):
        found += [item["description"] for item in quality.get("issues") or []]
    if acceptance.get("recommendation") == "reject":
        found += acceptance.get("reasons") or ["The Manager did not accept the last version"]
    for view in views:
        if view.get("recommendation") != "proceed":
            why = " ".join(view.get("reasons") or ["the customer would not pay for this look"])
            found = [*found[:4], NOT_FOR_SALE + why]
    return [text[:300] for text in found[:5]]


def revision_limit(brief):
    limit = brief.get("max_revision_rounds", 2)
    own = (brief.get("generation") or {}).get("design_brief") or {}  # The owner's own recipe.
    return min(limit, own.get("max_revision_rounds", limit))


def correction(revision, after, extra=None):
    return replace(
        PRODUCT,
        key=f"product-r{revision + 1}",
        goal=REVISION,
        after=after,
        revision=revision + 1,
        extra=extra or {},
    )


def hard_blocker(result):
    return next((item["reason"] for item in result.get("hard_blockers") or []), None)


# --- records ------------------------------------------------------------------------------


def tasks_for(session, workflow):
    return session.scalars(
        select(TeamTask)
        .where(TeamTask.workflow_id == workflow.id)
        .order_by(TeamTask.created_at, TeamTask.id)
    ).all()


def dependencies(session, task):
    return session.execute(
        select(TaskDependency, TeamTask)
        .join(TeamTask, TeamTask.id == TaskDependency.depends_on_id)
        .where(TaskDependency.task_id == task.id)
        .order_by(TeamTask.key)
    ).all()


def task_result(session, task):
    job = session.get(Job, task.job_id) if task.job_id else None
    return job.result if job and job.status == "succeeded" else {}


def results_for(session, tasks):
    return {
        task.key: task_result(session, task)
        for task in tasks
        if task.status == "succeeded" and task.processed
    }


def agent_for_role(session, role):
    agent = session.scalar(
        select(Agent).where(Agent.role == role, Agent.enabled.is_(True)).order_by(Agent.id).limit(1)
    )
    if not agent:
        raise DomainError("required_team_role_unavailable")
    return agent


def create_task(session, workflow, stage):
    """Caller holds the workflow row lock; one row per stage, so a tick cannot repeat it."""
    existing = {task.key: task for task in tasks_for(session, workflow)}
    if stage.key in existing:
        return existing[stage.key]
    if len(existing) >= workflow.max_steps:
        raise DomainError("workflow_step_limit", 403)
    agent = agent_for_role(session, stage.role)
    task = TeamTask(
        id=uuid.uuid4(),
        workflow_id=workflow.id,
        key=stage.key,
        agent_id=agent.id,
        kind=stage.kind,
        goal=stage.goal,
        specification={"complexity": stage.complexity, **stage.extra},
        depth=0,
        revision=stage.revision,
        status="pending",
        accepted=False,
        processed=False,
        phase=stage.phase,
    )
    session.add(task)
    session.flush()
    for key in stage.after:
        if key in existing:
            session.add(
                TaskDependency(
                    task_id=task.id, depends_on_id=existing[key].id, condition="completed"
                )
            )
    audit(
        session,
        "team.task_created",
        task.id,
        actor="worker",
        details={
            "workflow_id": str(workflow.id),
            "agent_id": task.agent_id,
            "kind": task.kind,
            "stage": task.key,
        },
    )
    session.flush()
    return task


def send_message(session, workflow, sender, proposal, event_key, *, task=None, job=None):
    old = session.scalar(
        select(AgentMessage).where(
            AgentMessage.workflow_id == workflow.id, AgentMessage.event_key == event_key
        )
    )
    if old:
        if (old.sender, old.recipient, old.body, old.kind) != (
            sender,
            proposal.recipient,
            proposal.body,
            proposal.kind,
        ):
            raise DomainError("message_idempotency_conflict", 409)
        if str(old.reply_to_id or "") != str(proposal.reply_to or "") or old.task_id != (
            task.id if task else None
        ):
            raise DomainError("message_idempotency_conflict", 409)
        return old
    count = session.scalar(
        select(func.count())
        .select_from(AgentMessage)
        .where(AgentMessage.workflow_id == workflow.id)
    )
    if count >= 128:
        raise DomainError("workflow_message_limit")
    if proposal.kind == "owner_recommendation" and proposal.recipient != "owner":
        raise DomainError("owner_recommendation_recipient", 422)
    if proposal.recipient != "owner":
        get_agent(session, proposal.recipient)
    reply = None
    if proposal.reply_to:
        try:
            reply = session.get(AgentMessage, uuid.UUID(proposal.reply_to))
        except ValueError:
            raise DomainError("invalid_reply_reference", 422) from None
        if (
            not reply
            or reply.workflow_id != workflow.id
            or reply.recipient != sender
            or reply.sender != proposal.recipient
        ):
            raise DomainError("message_reply_forbidden", 403)
    message = AgentMessage(
        id=uuid.uuid4(),
        workflow_id=workflow.id,
        task_id=task.id if task else None,
        job_id=job.id if job else None,
        sender=sender,
        recipient=proposal.recipient,
        kind=proposal.kind,
        body=proposal.body,
        reply_to_id=reply.id if reply else None,
        event_key=event_key,
        simulation=workflow.provider == "mock",
    )
    session.add(message)
    audit(
        session,
        "agent.message",
        message.id,
        actor=sender,
        details={
            "workflow_id": str(workflow.id),
            "recipient": proposal.recipient,
            "kind": proposal.kind,
        },
    )
    return message


def hand_over(session, workflow, task, job, recipient, kind, value):
    send_message(
        session,
        workflow,
        task.agent_id,
        MessageProposal(
            recipient=recipient, kind=kind, body=json.dumps(value, ensure_ascii=False)[:1600]
        ),
        f"job:{job.id}:{kind}",
        task=task,
        job=job,
    )


# --- agent input --------------------------------------------------------------------------


def visual_review_available(session, workflow):
    """Paid vision needs an owner-verified token quote for an enabled model."""
    if workflow.provider == "mock":
        return True
    if niche_category(workflow.brief) not in {None, "utility_3d"}:
        return False  # Only finished parts are photographed.
    from app.models import ModelRoute
    from app.visual_quality import vision_quote

    now = session.scalar(select(func.now()))
    models = session.scalars(
        select(ModelRoute.model)
        .where(ModelRoute.enabled.is_(True), ModelRoute.provider == workflow.provider)
        .distinct()
    )
    return any(vision_quote(model, now) for model in models)


def producible():
    """Deliverables which the installed tools can build from a declarative design."""
    from app.product_engine import DEFAULT_DELIVERABLE, production_options

    outputs = sorted(
        {
            name.rsplit(".", 1)[-1]
            for item in production_options()
            if item["available"] and item["declarative_design"]
            for name in item["design_outputs"]
        }
    )
    return {
        "deliverables": outputs,
        "categories": [key for key, value in DEFAULT_DELIVERABLE.items() if value in outputs],
        "limits": "Bounded solids of one connected piece, spreadsheets, simple drawings, "
        "text documents and inactive n8n drafts; no photography, custom code or "
        "external services. A spreadsheet is exactly one sheet: up to 12 labelled "
        "columns and equal rows, where a calculated column adds, "
        "subtracts, multiplies or divides two earlier columns of the same row. It has no totals, "
        "second sheet, instructions text, dropdowns or conditional formats. A solid and its "
        "source carry no text or labels; notes belong in the product description. The host adds "
        "two pictures of the finished solid by itself",
        "checks": "The host reads the stored files: sheet names, headers, formulas and one blank "
        "and one filled example row; text of documents and drawings; size, volume, "
        "watertightness and number of separate pieces of solids; every ordered function in "
        "checks.fits at its place in the solid, or that it stands upright; walls thinner than "
        "1 mm; cuts that remove nothing; small holes covered by another body. "
        "Nobody prints, opens Excel or tests with customers",
    }


def niche_category(brief):
    """The kind of product the chosen niche was compared as; the order must keep it."""
    from app.product_engine import DEFAULT_DELIVERABLE

    found = next(
        (
            item.get("category")
            for item in brief.get("candidates", [])
            if item["niche"] == brief.get("selected_niche")
        ),
        None,
    )
    return found if found in DEFAULT_DELIVERABLE else None


def past_niches(session, workflow):
    """The host's own register of what real campaigns already chose. No agent ever receives it."""
    if workflow.provider == "mock":
        return []
    chosen = Workflow.brief["selected_niche"].astext
    rows = session.scalars(
        select(chosen)
        .where(
            Workflow.id != workflow.id, Workflow.provider == workflow.provider, chosen.is_not(None)
        )
        .order_by(Workflow.created_at.desc())
        .limit(30)
    ).all()
    return list(dict.fromkeys(rows))


def owner_inputs(brief):
    """Figures given by the owner; an agent may only fill the missing ones."""
    values = brief.get("economics", {})
    known = {key: value for key, value in values.items() if value is not None}
    return known if set(known) - {"currency"} else {}


def coordination(session, workflow, task):
    brief = workflow.brief
    value = {
        "phase": task.phase,
        "kind": task.kind,
        "goal": task.goal,
        "revision": task.revision,
        "deadline": workflow.deadline.isoformat(),
        "remaining_cost_usd": str(remaining_cost(session, workflow)),
        "autonomous_scope": bool(brief.get("autonomous")),
        "visual_review_available": visual_review_available(session, workflow),
        "recovery_feedback": task.specification.get("recovery_feedback"),
    }
    if task.phase != "initial_assessment":
        value["task_key"] = task.key
    if task.kind in {"research", "assessment", "planning"}:
        value["production"] = producible()
    if task.key.startswith("niches"):
        value["step"] = "name_candidates"
    elif task.kind == "research":
        value["step"] = "compare_candidates"
        value["candidates"] = [
            {key: item.get(key) for key in ("niche", "category", "evidence_ids")}
            for item in brief.get("candidates", [])
        ]
    elif task.key in ORDERS:
        value["step"] = "product_order"
        if category := niche_category(brief):
            value["production"]["categories"] = [category]
    elif task.key == "questions":
        value["step"] = "review_order"
    if task.key == FINAL_ORDER.key:
        asked = results_for(session, tasks_for(session, workflow))["questions"]
        value.update(current_order=brief["product_order"], creator_questions=asked["questions"])
    if task.kind == "finance" and owner_inputs(brief):
        value["owner_inputs"] = owner_inputs(brief)
    return value


def market_context(session, brief, sources):
    """Host-derived signals; what the data lacks is presented as a gap, never as a veto."""
    from app.research_engine import research_context

    value = research_context(session, brief, sources)
    for item in value["opportunities"]:
        item["recorded_gaps"] = item.pop("product_blockers", [])
        item.pop("product_eligible", None)
    return value


def build_context(session, workflow, task):
    from app.research_engine import agent_source_view

    brief = workflow.brief
    context = {
        "brief": {
            key: value
            for key, value in brief.items()
            if key not in INTERNAL_BRIEF or (key == "rejected_niches" and value)
        },
        "coordination": coordination(session, workflow, task),
    }
    before = {previous.key: previous for _, previous in dependencies(session, task)}
    results = results_for(session, tasks_for(session, workflow))
    if brief.get("purpose") == "strategy":
        context.update(
            metrics=performance_metrics(brief["performance"]),
            observed_performance=results.get("performance", {}),
            learning=results.get("learning", {}),
            sources=[],
            scope="Independent evaluation of proposed changes",
        )
        if task.kind == "learning":
            context["feedback"] = brief["feedback"]
        return fitting(session, task, context)

    if task.phase in CLOSING_PHASES:
        context["brief"] = {
            key: brief[key]
            for key in ("title", "objective", "purpose", "learning_report_ids", "integration_test")
            if key in brief
        }
        if task.phase == "learning_review":
            row = session.get(SharedExperience, uuid.UUID(brief["learning_report_ids"][0]))
            context.update(
                learning={
                    **results["learning"],
                    "campaign_report": row.content["campaign_review"],
                },
                sources=[],
                scope="Independent evaluation of proposed changes",
            )
        return fitting(session, task, context)

    context["niches"] = [item["niche"] for item in brief.get("candidates", [])] or brief["niches"]
    if not task.key.startswith("niches"):
        rows = niche_search.evidence(session, workflow)
        context["sources"] = [agent_source_view(row) for row in rows]
    if brief.get("selected_niche"):
        context["niches"] = [brief["selected_niche"]]
        context["finance"] = calculate_finance(brief["economics"])
        context["market_intelligence"] = market_context(session, brief, rows)
        context["research"] = selected_research(brief, results)
    if "finance" in results:
        context["financial_analysis"] = results["finance"]
        context["finance"] = results["finance"].get("calculations", context.get("finance", {}))
    if task.kind in {"planning", "creation"} or task.phase == "acceptance":
        context["decisions"] = {
            key: {
                name: results[key].get(name)
                for name in ("recommendation", "reasons", "risks", "hard_blockers")
            }
            for key in ("manager", "reviewer", "order")
            if key in results
        }
    if task.key in {QUESTIONS.key, FINAL_ORDER.key}:
        # The order is under review, not the market it came from.
        for key in MARKET_MATERIAL:
            context.pop(key, None)
        if task.key == "questions":
            context["generation"] = brief["product_order"]
    if task.kind == "creation":
        add_production(session, workflow, task, context, before)
    products = [previous for previous in before.values() if previous.kind == "creation"]
    if task.kind == "quality" or task.phase == "acceptance" or is_look(task.key):
        from app.products import quality_context

        artifact_id = task_result(session, products[0]).get("artifact_id") if products else None
        if not artifact_id:
            raise DomainError("quality_artifact_required")
        context["artifact_id"] = artifact_id
        if task.kind == "quality":
            context["product"] = task_result(session, products[0])
        else:
            context["product"], context["artifact_qa"] = quality_context(
                session, uuid.UUID(artifact_id)
            )
            if is_look(task.key):
                for key in set(MARKET_MATERIAL) - {"research"}:
                    context.pop(key, None)
                return fitting(session, task, context)
            report = next(
                (task_result(session, row) for row in before.values() if row.kind == "quality"), {}
            )
            # File checks and the order are already in artifact_qa and product.
            context["quality"] = {
                key: report.get(key)
                for key in ("verdict", "issues", "requirement_reviews", "limitations")
            }
            for key in MARKET_MATERIAL:
                context.pop(key, None)
    return fitting(session, task, context)


def selected_research(brief, results):
    """The chosen niche in full; the losing ones stay recorded in their own job."""
    result = results[max(key for key in results if key.startswith("research"))]
    findings = [
        item for item in result["findings"] if normalize(item["niche"]) == brief["selected_niche"]
    ]
    return {**result, "findings": findings or result["findings"][:1]}


def corrections(quality):
    """What Quality wants changed; its full report stays with its own job and the files."""
    files = (quality.get("file_checks") or {}).get("files", {})
    return {
        "verdict": quality.get("verdict"),
        "issues": quality.get("issues"),
        "requirements": [
            {key: item.get(key) for key in ("criterion_id", "verdict", "explanation", "correction")}
            for item in quality.get("requirement_reviews") or []
            if item.get("verdict") != "pass"
        ],
        "failed_file_checks": {
            name: failed
            for name, item in files.items()
            if (failed := [key for key, passed in item["checks"].items() if not passed])
        },
        "measured_in_failed_files": {
            name: item.get("details", {}) for name, item in files.items() if not item.get("passed")
        },
    }


def add_production(session, workflow, task, context, before):
    context["generation"] = workflow.brief.get("generation") or workflow.brief.get("product_order")
    if not task.revision:
        return
    context["version_note"] = task.goal[:400]
    # The order is settled: a correction needs the order, the last version and what failed.
    for key in (*MARKET_MATERIAL, "decisions"):
        context.pop(key, None)
    product = next(row for row in before.values() if row.kind == "creation")
    if task.specification.get("design_failure_of"):
        from app.response_repair import HINTS

        run = session.scalar(
            select(Run).where(Run.job_id == product.job_id).order_by(Run.attempt.desc()).limit(1)
        )
        context["previous_product"] = (run.result or {}) if run else {}
        failure = session.get(Job, product.job_id).error_code
        context["feedback"] = {
            "execution_error": failure,
            "instruction": "Repair the declarative design or choose an available adapter; "
            "do not weaken the order. " + HINTS.get(failure, ""),
        }
        return
    previous = task_result(session, product)
    context["parent_artifact_id"] = previous.get("artifact_id")
    context["previous_product"] = {
        **{
            key: previous[key]
            for key in (
                "title",
                "description",
                "sections",
                "usage_instructions",
                "provenance_notes",
                "file_names",
            )
            if key in previous
        },
        "design": described((previous.get("generation") or {}).get("design")),
    }
    for row in before.values():
        if row.kind == "quality":
            context["feedback"] = corrections(task_result(session, row))
    if team := {
        row.key.split("-")[1]: task_result(session, row).get("reasons")
        for row in before.values()
        if is_look(row.key)
    }:
        context["feedback"]["team_review"] = team
    for row in before.values():
        if row.phase == "acceptance":
            rejected = task_result(session, row)
            context["feedback"] = {
                **context.get("feedback", {}),
                "final_acceptance": {
                    key: rejected.get(key) for key in ("recommendation", "reasons", "risks")
                },
            }


def fitting(session, task, context):
    fields = INPUT_CONTRACTS[get_agent(session, task.agent_id).role].model_fields
    return {key: value for key, value in context.items() if key in fields}


def freeze(session, workflow, tasks):
    """Both first assessments get one identical package, without the other's opinion."""
    pair = [
        task for task in tasks if task.phase == "initial_assessment" and task.frozen_input is None
    ]
    if not pair:
        return
    from app.context_fitting import optional_context_variants

    shared = build_context(session, workflow, pair[0])
    shared["coordination"].pop("recovery_feedback", None)
    for candidate, _ in optional_context_variants(shared):
        shared = candidate
    for task in pair:
        task.frozen_input = copy.deepcopy(shared)


def enrich_input(session, workflow, task, context, agent):
    """Host-owned fields added at admission; a caller can never supply them."""
    if task.phase == "initial_assessment":
        if task.frozen_input is None:
            raise DomainError("initial_evidence_not_frozen")
        context = copy.deepcopy(task.frozen_input)
        if task.specification.get("recovery_feedback"):
            context["coordination"]["recovery_feedback"] = task.specification["recovery_feedback"]
        return context
    context["coordination"] = coordination(session, workflow, task)
    messages = session.scalars(
        select(AgentMessage)
        .where(
            AgentMessage.workflow_id == workflow.id,
            AgentMessage.recipient == agent.id,
            AgentMessage.sender == "owner",
        )
        .order_by(AgentMessage.created_at.desc(), AgentMessage.id.desc())
        .limit(4)
    ).all()
    context["coordination"]["messages"] = [
        {
            "id": str(row.id),
            "sender": row.sender,
            "kind": row.kind,
            "body": row.body[:500],
            "untrusted_context": True,
        }
        for row in reversed(messages)
    ]
    if "tools:invoke" in agent.permissions and "memory.read" in agent.allowed_tools:
        retrieved = experiences(
            session,
            workflow_id=workflow.id,
            agent_id=agent.id,
            query=task.goal,
            include_simulated=workflow.provider == "mock",
            simulation_only=workflow.provider == "mock",
            include_hypotheses=agent.role == "learning",
            limit=6 if agent.role == "learning" else 2,
        )
        if agent.role == "market_research":
            # New ideas start from the brief; only lessons approved by the owner carry over.
            retrieved = [
                item for item in retrieved if item["kind"] == "lesson" and item["owner_approved"]
            ]
        context["shared_experience"] = [
            {**item, "summary": item["summary"][:200]} for item in retrieved
        ]
    return context


# --- money and admission ------------------------------------------------------------------


def workflow_jobs(session, workflow):
    return session.scalars(
        select(Job).where(Job.execution_snapshot["workflow_id"].astext == str(workflow.id))
    ).all()


def remaining_cost(session, workflow):
    jobs = workflow_jobs(session, workflow)
    job_ids = [job.id for job in jobs]
    costs = session.scalars(
        select(CostEntry).join(Run, Run.id == CostEntry.run_id).where(Run.job_id.in_(job_ids))
    ).all()
    held = dict(
        session.execute(
            select(BudgetReservation.job_id, func.sum(BudgetReservation.amount_usd))
            .where(
                BudgetReservation.job_id.in_(job_ids),
                BudgetReservation.status.in_(["held", "uncertain"]),
            )
            .group_by(BudgetReservation.job_id)
        ).all()
    )
    # Pending jobs have quotes but no reservation yet. Running jobs must not count twice.
    committed = sum(
        (
            max(
                held.get(job.id, Decimal("0")),
                Decimal(job.execution_snapshot["route"]["reservation_usd"])
                if job.status not in TERMINAL
                else Decimal("0"),
            )
            for job in jobs
        ),
        Decimal("0"),
    )
    return (
        max(
            Decimal("0"),
            workflow.max_cost_usd
            - sum((cost.amount or Decimal("0") for cost in costs), Decimal("0"))
            - committed,
        )
        if all(cost.amount is not None for cost in costs)
        else Decimal("0")
    )


def assessments_clear(session, workflow):
    results = results_for(session, tasks_for(session, workflow))
    pair = [results.get(key) for key in ("manager", "reviewer")]
    return all(result and not hard_blocker(result) for result in pair)


def product_granted(session, workflow, task):
    """The owner's grant: the whole autonomous campaign, or this one product and its fixes."""
    from app.campaign_policy import autonomous_policy

    if autonomous_policy(session, workflow):
        return True
    root = next(
        row for row in tasks_for(session, workflow) if row.kind == "creation" and not row.revision
    )
    gates = session.scalars(
        select(Approval).where(
            Approval.kind == "workflow_product",
            Approval.status == "approved",
            Approval.payload["workflow_id"].astext == str(workflow.id),
            Approval.expires_at > func.now(),
        )
    ).all()
    return any(
        str(root.id) in gate.payload.get("creation_tasks", [])
        and task.revision <= gate.payload.get("max_revision_rounds", 0)
        for gate in gates
    )


def product_gate(session, workflow, task):
    """Production needs both clear assessments and the owner's grant; ask for a missing one."""
    if not assessments_clear(session, workflow):
        return False
    if product_granted(session, workflow, task):
        return True
    if workflow.status != "running":
        return False
    tasks = tasks_for(session, workflow)
    root = next(row for row in tasks if row.kind == "creation" and not row.revision)
    jobs = {row.key: str(row.job_id) for row in tasks if row.key in {"manager", "reviewer"}}
    approval = Approval(
        id=uuid.uuid4(),
        kind="workflow_product",
        payload={
            "workflow_id": str(workflow.id),
            "task_id": str(task.id),
            "manager_job": jobs["manager"],
            "reviewer_job": jobs["reviewer"],
            "creation_tasks": [str(root.id)],
            "max_revision_rounds": workflow.brief.get("max_revision_rounds", 2),
            "scope": "Offline original prototypes only; no publication or budget change",
        },
        expires_at=min(workflow.deadline, session.scalar(select(func.now())) + timedelta(hours=24)),
    )
    session.add(approval)
    workflow.status, workflow.gate_approval_id = "waiting_approval", approval.id
    audit(session, "workflow.product_approval_requested", workflow.id, actor="worker")
    return False


def admit(session, workflow, task, settings, *, retry_of=None):
    """Put one prepared step in the queue, inside every budget that applies to it."""
    from app.campaign_policy import for_workflow, policy, portfolio
    from app.execution import enqueue_agent

    if len(workflow_jobs(session, workflow)) >= workflow.max_steps:
        raise DomainError("workflow_step_limit", 403)
    context = (
        copy.deepcopy(task.frozen_input)
        if task.phase == "initial_assessment"
        else build_context(session, workflow, task)
    )
    if context is None:
        raise DomainError("initial_evidence_not_frozen")
    cap = remaining_cost(session, workflow)
    campaign_id = for_workflow(session, workflow.id)
    account_keys = ["system", f"agent:{task.agent_id}"]
    if campaign_id:
        cap = min(cap, policy(portfolio(session, campaign_id)).max_job_cost_usd)
        account_keys.append(f"campaign:{campaign_id}")
    for account in session.scalars(
        select(BudgetAccount).where(BudgetAccount.key.in_(account_keys))
    ):
        limit = (
            min(account.limit_usd, settings.api_budget)
            if account.key == "system"
            else account.limit_usd
        )
        cap = min(cap, max(Decimal("0"), limit - account.spent_usd - account.held_usd))
        if account.blocked:
            cap = Decimal("0")
    request = AgentJobCreate(
        agent_id=task.agent_id,
        text=json.dumps(context, ensure_ascii=False),
        provider=workflow.provider,
        complexity=task.specification.get("complexity", 1),
        max_cost_usd=cap,
        max_output_tokens=get_agent(session, task.agent_id).max_output_tokens,
        max_attempts=1,
        workflow_id=str(workflow.id),
        stage=task.key,
        timeout_seconds=min(
            1800 if task.kind == "creation" else 300,
            max(0.2, (workflow.deadline - session.scalar(select(func.now()))).total_seconds()),
        ),
    )
    key = f"team:{workflow.id}:{task.id}" + (f":retry:{retry_of}" if retry_of else "")
    job, _ = enqueue_agent(session, request, key, settings, team_task=task)
    task.job_id, task.status = job.id, "submitted"
    if retry_of:
        stage = session.scalar(
            select(WorkflowStage)
            .where(WorkflowStage.workflow_id == workflow.id, WorkflowStage.stage == task.key)
            .with_for_update()
        )
        if not stage or stage.job_id != retry_of:
            raise DomainError("retry_stage_changed", 409)
        stage.job_id = job.id
    else:
        session.add(WorkflowStage(workflow_id=workflow.id, stage=task.key, job_id=job.id))
    for _, previous in dependencies(session, task):
        audit(
            session,
            "agent.handoff",
            workflow.id,
            actor="worker",
            job_id=job.id,
            details={
                "workflow_id": str(workflow.id),
                "source_agent": previous.agent_id,
                "target_agent": task.agent_id,
                "source_job_id": str(previous.job_id),
                "target_job_id": str(job.id),
                "kind": "feedback" if task.kind == "creation" and task.revision else "result",
                "simulation": workflow.provider == "mock",
            },
        )


def validate_task_execution(session, job):
    """Checked again right before the paid call: nothing may have changed since admission."""
    task = session.get(TeamTask, uuid.UUID(job.execution_snapshot["team_task_id"]))
    if (
        not task
        or task.job_id != job.id
        or task.agent_id != job.agent_id
        or task.status != "submitted"
        or not all(
            previous.status == "succeeded"
            or task.specification.get("design_failure_of") == str(previous.id)
            for _, previous in dependencies(session, task)
        )
    ):
        raise DomainError("team_task_no_longer_ready", 403)
    workflow = session.get(Workflow, task.workflow_id)
    if (
        not workflow
        or workflow.status != "running"
        or workflow.deadline <= session.scalar(select(func.now()))
    ):
        raise DomainError("workflow_not_executable", 403)
    if task.kind != "creation":
        return
    if not assessments_clear(session, workflow):
        raise DomainError("reviewer_veto_pending", 403)
    if task.revision > workflow.brief.get("max_revision_rounds", 2):
        raise DomainError("product_revision_limit", 403)
    if not product_granted(session, workflow, task):
        raise DomainError("product_approval_required", 403)


# --- results ------------------------------------------------------------------------------


def accept_result(session, workflow, task, job):
    """Record one answer. A DomainError here is a broken answer and allows one bounded repair."""
    result = job.result or {}
    accepted = True
    if task.key.startswith("niches"):
        name_candidates(session, workflow, result)
    elif task.kind == "research":
        select_niche(session, workflow, result)
    elif task.key in ORDERS:
        order_product(session, workflow, task, job, result)
    elif task.kind == "quality":
        accepted = check_quality(session, workflow, task, job, result)
    elif task.kind == "assessment":
        accepted = not hard_blocker(result) and (
            task.phase != "acceptance" or result.get("recommendation") != "reject"
        )
        looked = is_look(task.key)
        if not looked and get_agent(session, task.agent_id).role == "independent_reviewer":
            advise_owner(session, workflow, task, job, result)
        if looked or (task.phase == "acceptance" and not accepted):
            hand_over(
                session,
                workflow,
                task,
                job,
                agent_for_role(session, "product_creator").id,
                "feedback",
                {"reasons": result.get("reasons")},
            )
    elif task.kind == "reconciliation":
        from app.learning_memory import record_review

        for _, previous in dependencies(session, task):
            if previous.kind == "learning":
                record_review(session, previous.job_id, job)
        advise_owner(session, workflow, task, job, result)
    task.status, task.accepted, task.processed = "succeeded", accepted, True


def advise_owner(session, workflow, task, job, result):
    hand_over(
        session,
        workflow,
        task,
        job,
        "owner",
        "owner_recommendation",
        {
            key: result.get(key)
            for key in ("recommendation", "hard_blockers", "blockers", "reasons", "risks")
        },
    )


def name_candidates(session, workflow, result):
    candidates = niche_search.candidates_from(result.get("findings", []))
    rejected = set(workflow.brief.get("rejected_niches", []))
    candidates = [item for item in candidates if item["niche"] not in rejected]
    if not candidates:
        raise DomainError("niche_candidates_required", 422)
    past = past_niches(session, workflow)
    repeated = [item["niche"] for item in candidates if niche_search.repeats(item["niche"], past)]
    if repeated:
        # With nothing new left, the next set of niches gets its chance.
        candidates = [item for item in candidates if item["niche"] not in repeated]
        workflow.brief = {
            **workflow.brief,
            "rejected_niches": workflow.brief.get("rejected_niches", []) + repeated,
        }
        audit(
            session,
            "research.repeated_niches_dropped",
            workflow.id,
            actor="worker",
            details={"niches": repeated},
        )
    workflow.brief = {
        key: value
        for key, value in {**workflow.brief, "candidates": candidates}.items()
        if key != "search"
    }


def select_niche(session, workflow, result):
    brief = workflow.brief
    known = {item["niche"]: item for item in brief["candidates"]}
    chosen = normalize(result.get("selected_niche") or "")[:128]
    if chosen and chosen not in known:
        raise DomainError("selected_niche_unknown", 422)
    if not chosen and len(known) == 1:
        # Nothing to compare: both assessments judge the only niche on its evidence.
        chosen = next(iter(known))
    found = [item for item in result.get("findings", []) if normalize(item["niche"]) == chosen]
    sets = sum(task.key.startswith("niches") for task in tasks_for(session, workflow))
    if not brief["niches"] and sets >= NICHE_SETS:
        # The last set: a weak purchase case is a risk to name, not a reason to end with nothing.
        ranked = [normalize(item["niche"]) for item in result.get("findings", [])]
        chosen = chosen or next((name for name in ranked if name in known), next(iter(known)))
    elif not brief["niches"] and not worth_paying(found):
        # Nobody would pay here: the next set of niches gets its chance.
        chosen = ""
    if not chosen:
        workflow.brief = {
            **brief,
            "rejected_niches": brief.get("rejected_niches", []) + list(known),
            **({} if brief["niches"] else {"candidates": []}),
        }
        return
    found = [item for item in result.get("findings", []) if normalize(item["niche"]) == chosen]
    cited = [ref for finding in found for ref in finding.get("evidence_ids", [])]
    evidence_ids = list(dict.fromkeys(cited or known[chosen]["evidence_ids"]))[:32]
    candidates = [
        {**item, "evidence_ids": evidence_ids} if item["niche"] == chosen else item
        for item in brief["candidates"]
    ]
    workflow.brief = {
        **brief,
        "selected_niche": chosen,
        "niches": [chosen],
        "candidates": candidates,
        "research_evidence_ids": list(
            dict.fromkeys(brief.get("research_evidence_ids", []) + evidence_ids)
        )[:80],
    }
    audit(
        session,
        "research.niche_selected",
        workflow.id,
        actor="market-research",
        details={"niche": chosen, "compared": len(known), "sources": len(evidence_ids)},
    )
    publish_candidates(session, workflow)


def worth_paying(findings):
    """A missing proof of payment is a risk; no reason to pay at all is a wrong product.

    Campaign 012 ended without a product because a cautious model never says clearly_better.
    """
    better = {"clearly_better", "slightly_better"}
    return any((item.get("purchase") or {}).get("against_free") in better for item in findings)


def publish_candidates(session, workflow):
    """Show the compared niches in the campaign's research portfolio."""
    root_id = workflow.brief.get("research_portfolio_id")
    if not workflow.brief.get("autonomous") or not root_id:
        return
    root = session.scalar(
        select(ResearchPortfolio)
        .where(ResearchPortfolio.id == uuid.UUID(root_id))
        .with_for_update()
    )
    stored = {item["id"]: item for item in root.state["candidates"]}
    for item in workflow.brief["candidates"]:
        key = niche_search.candidate_id(item["niche"])
        if key not in stored and len(stored) >= root.state["targets"]["discovery"]:
            break
        stored[key] = {
            **stored.get(key, {}),
            "id": key,
            "niche": item["niche"],
            "category": item.get("category") or "utility_3d",
            "customer_segment": item.get("customer") or "not_established",
            "evidence_ids": item["evidence_ids"],
            "state": "hypothesis",
        }
    root.state = {**root.state, "candidates": list(stored.values())}


def order_product(session, workflow, task, job, result):
    from app.product_engine import (
        DEFAULT_DELIVERABLE,
        check_ordered_functions,
        check_proposed_product,
    )
    from app.product_specs import ProductSpec

    if not result.get("product_order"):
        raise DomainError("product_order_required", 422)
    spec = ProductSpec.model_validate(result["product_order"])
    spec.design = None  # The Creator designs; the order only says what must be delivered.
    if spec.design_brief and spec.requirements:
        # The host picks the tools. One tool named for two kinds of files twice voided a good order.
        spec.design_brief.allowed_adapters = []
        spec.requirements.preferred_adapters, spec.requirements.max_adapters = [], 3
        category = niche_category(workflow.brief)
        if category and (
            spec.requirements.category != category
            or DEFAULT_DELIVERABLE[category] not in spec.requirements.deliverables
        ):
            raise DomainError("product_kind_changed", 422)
        if spec.requirements.category == "utility_3d":
            # Every part comes with its editable source and with pictures of the finished file.
            spec.requirements.render = True
            if not {"scad", "step"} & set(spec.requirements.deliverables):
                spec.requirements.deliverables.append("scad")
            spec.design_brief.checks.visual_targets = []  # The pictures always show the part.
            workflow.brief = {
                **workflow.brief,
                "team_review": visual_review_available(session, workflow),
            }
    check_proposed_product(spec, visual_review=visual_review_available(session, workflow))
    check_ordered_functions(spec)
    workflow.brief = {
        **workflow.brief,
        "product_order": spec.model_dump(mode="json"),
        "reference_queries": result.get("reference_queries")
        or workflow.brief.get("reference_queries", []),
    }
    brief = spec.design_brief
    hand_over(
        session,
        workflow,
        task,
        job,
        agent_for_role(session, "product_creator").id,
        "decision",
        {
            "order": brief.goal if brief else "Standard private workbook",
            "customer": brief.customer if brief else None,
            "criteria": [item.requirement for item in brief.criteria] if brief else [],
        },
    )


def check_quality(session, workflow, task, job, result):
    from app.campaign_policy import autonomous_policy
    from app.quality_gate import quality_passed

    if quality_passed(result):
        return True
    config = autonomous_policy(session, workflow)
    if (
        result.get("product_review", {}).get("citation_error")
        and config
        and task.specification.get("recovery_attempts", 0) < config.max_recovery_attempts
    ):
        # The evidence exists but was cited wrongly; the verdict itself is not changed.
        raise DomainError("quality_review_citation_invalid", 422)
    hand_over(
        session,
        workflow,
        task,
        job,
        agent_for_role(session, "product_creator").id,
        "feedback",
        {"issues": result.get("issues"), "review": result.get("product_review")},
    )
    return False


def reject_answer(session, workflow, task, job, exc):
    """Treat an answer that breaks a host rule like an invalid response: one bounded repair."""
    from app.campaign_policy import autonomous_policy
    from app.response_repair import PROPOSAL_HINTS
    from app.workflow_controls import repairable_response

    if exc.code not in PROPOSAL_HINTS:
        return False
    previous = job.error_code
    job.error_code = exc.code
    if not repairable_response(autonomous_policy(session, workflow), task, job):
        job.error_code = previous
        return False
    job.status, task.processed = "failed", False
    audit(
        session,
        "team.answer_rejected",
        workflow.id,
        actor="worker",
        job_id=job.id,
        details={"code": exc.code, "stage": task.key},
    )
    return True


def correctable_design(session, workflow, task, job):
    """A known-billed design failure becomes a new bounded version, never an uncertain retry."""
    from app.response_repair import DESIGN_ERRORS

    spec = workflow.brief.get("generation") or workflow.brief.get("product_order") or {}
    if task.kind != "creation" or not spec.get("design_brief"):
        return False
    if job.error_code not in DESIGN_ERRORS and not (job.error_code or "").startswith(
        ("product_", "dynamic_design_", "design_", "invalid_product_")
    ):
        return False
    cost = session.scalar(
        select(CostEntry)
        .join(Run, Run.id == CostEntry.run_id)
        .where(Run.job_id == job.id)
        .order_by(Run.attempt.desc())
        .limit(1)
    )
    return bool(cost and cost.amount is not None and cost.state in {"known", "reconciled"})


def settle(session, workflow, settings):
    """Take over finished jobs. Returns False when this tick must not start anything new."""
    from app.campaign_policy import autonomous_policy
    from app.workflow_controls import repairable_response, retry

    closing = "closing" in workflow.brief
    for task in tasks_for(session, workflow):
        if not task.job_id or task.processed:
            continue
        job = session.get(Job, task.job_id)
        if job.status == "succeeded":
            try:
                with session.begin_nested():
                    accept_result(session, workflow, task, job)
            except DomainError as exc:
                if closing and task.phase not in CLOSING_PHASES:
                    task.status, task.processed = "failed", True
                elif not reject_answer(session, workflow, task, job, exc):
                    finish(session, workflow, "failed", exc.code)
                    return False
        if job.status != "failed":
            continue
        # A step that was still running when the result was decided is only recorded.
        leftover = closing and task.phase not in CLOSING_PHASES
        redesign = leftover or correctable_design(session, workflow, task, job)
        if not redesign and repairable_response(autonomous_policy(session, workflow), task, job):
            if any(row.status == "running" for row in workflow_jobs(session, workflow)):
                return False
            try:
                with session.begin_nested():
                    retry(session, workflow, job, settings, automatic=True)
            except DomainError as exc:
                if not closing:
                    raise
                finish(session, workflow, "failed", exc.code)
                return False
            continue
        task.status, task.processed = "failed", True
        remember(
            session,
            f"task:{task.id}:failure",
            "failure",
            {
                "summary": job.error_code,
                "job_id": str(job.id),
                "measurement": execution_measurement(session, job),
            },
            workflow_id=workflow.id,
            task=task,
            job=job,
            agent_id=task.agent_id,
            simulation=workflow.provider == "mock",
        )
        if not redesign and not is_look(task.key):
            finish(session, workflow, "failed", "task_failed:" + (job.error_code or "unknown"))
            return False
    session.flush()
    return not any(task.status == "submitted" for task in tasks_for(session, workflow))


def finish(session, workflow, status, code=None):
    """End the campaign. The decided result is kept while Learning still reviews it."""
    closing = workflow.brief.get("closing")
    if closing:
        if code:
            audit(
                session,
                "learning.campaign_lesson_incomplete",
                workflow.id,
                actor="worker",
                details={"code": code},
            )
        status, code = closing["status"], closing["code"]
        workflow.brief = {key: value for key, value in workflow.brief.items() if key != "closing"}
        for task in tasks_for(session, workflow):
            if task.phase in CLOSING_PHASES and task.status == "pending":
                task.status, task.processed = "failed", True
    elif lesson_possible(session, workflow, code):
        workflow.brief = {**workflow.brief, "closing": {"status": status, "code": code}}
        return
    workflow.status, workflow.error_code = status, code[:64] if code else None
    if closing:
        from app.learning_analysis import settle_report

        settle_report(session, workflow)
    simulation = workflow.provider == "mock"
    if status == "completed":
        remember(
            session,
            f"workflow:{workflow.id}:complete",
            "outcome",
            {"summary": "Campaign process completed within host limits; nothing was published"},
            workflow_id=workflow.id,
            simulation=simulation,
        )
        audit(
            session,
            "workflow.completed",
            workflow.id,
            actor="worker",
            details={"purpose": workflow.brief.get("purpose"), "simulation": simulation},
        )
        return
    audit(
        session,
        "workflow.failed" if status == "failed" else "workflow.stopped_by_result",
        workflow.id,
        actor="worker",
        details={"code": code},
    )


def lesson_possible(session, workflow, code):
    """Only inside the owner's autonomous grant and what is left of its limits."""
    from app.campaign_policy import autonomous_policy

    if workflow.brief.get("purpose") == "strategy" or code in NO_LESSON:
        return False
    if any(task.phase in CLOSING_PHASES for task in tasks_for(session, workflow)):
        return False
    jobs = workflow_jobs(session, workflow)
    if not jobs or len(jobs) + 2 > workflow.max_steps:
        return False
    if workflow.provider != "mock" and not remaining_cost(session, workflow):
        return False
    try:
        return bool(autonomous_policy(session, workflow))
    except DomainError:
        return False


def close(session, workflow, settings):
    """Learning, then its independent review. Any failure here leaves the result untouched."""
    from app.learning_analysis import record_campaign

    done = results_for(session, tasks_for(session, workflow))
    if "learning_review" in done:
        finish(session, workflow, "completed")
        return
    try:
        with session.begin_nested():
            if "learning" in done:
                stage = CAMPAIGN_LESSON_REVIEW
            else:
                stage, ending = CAMPAIGN_LESSON, workflow.brief["closing"]
                report_id = record_campaign(session, workflow, ending["status"], ending["code"])
                workflow.brief = {**workflow.brief, "learning_report_ids": [str(report_id)]}
            admit(session, workflow, create_task(session, workflow, stage), settings)
    except DomainError as exc:
        finish(session, workflow, "failed", exc.code)


# --- one controller tick ------------------------------------------------------------------


def advance(session, workflow, settings):
    if workflow.deadline <= session.scalar(select(func.now())):
        finish(session, workflow, "failed", "workflow_deadline")
        return
    if not settle(session, workflow, settings):
        return
    if over_budget(session, workflow):
        return
    if "closing" in workflow.brief:
        close(session, workflow, settings)
        return
    prepare_search(session, workflow)
    if niche_search.step(session, workflow):
        return
    tasks = tasks_for(session, workflow)
    pending = [task for task in tasks if task.status == "pending"]
    try:
        if not pending:
            stages = next_stages(workflow.brief, tasks, results_for(session, tasks))
            pending = [create_task(session, workflow, stage) for stage in stages]
        freeze(session, workflow, pending)
        for task in pending:
            if task.kind == "creation" and not product_gate(session, workflow, task):
                return
            with session.begin_nested():
                admit(session, workflow, task, settings)
    except Outcome as outcome:
        if outcome.open_issues:
            workflow.brief = {**workflow.brief, "open_issues": outcome.open_issues}
        status = "failed" if outcome.code in UNFINISHED else "stopped"
        finish(session, workflow, status if outcome.code else "completed", outcome.code)
    except DomainError as exc:
        if getattr(exc, "routing_diagnostics", None):
            workflow.brief = {**workflow.brief, "execution_blocker": exc.routing_diagnostics}
        finish(session, workflow, "failed", exc.code)


def over_budget(session, workflow):
    entries = session.scalars(
        select(CostEntry)
        .join(Run, Run.id == CostEntry.run_id)
        .where(Run.job_id.in_([job.id for job in workflow_jobs(session, workflow)]))
    ).all()
    known = sum((row.amount for row in entries if row.amount is not None), Decimal("0"))
    workflow.spent_usd = known
    if any(row.amount is None for row in entries):
        finish(session, workflow, "failed", "workflow_cost_uncertain")
    elif known > workflow.max_cost_usd:
        finish(session, workflow, "failed", "workflow_budget_exceeded")
    else:
        return False
    return True


def prepare_search(session, workflow):
    """Owner-named niches become candidates; only an authorized campaign reads the network."""
    brief = workflow.brief
    if brief.get("purpose") == "strategy" or brief.get("selected_niche"):
        return
    if brief["niches"] and "candidates" not in brief:
        brief = workflow.brief = {
            **brief,
            "candidates": niche_search.candidates_from(
                [{"niche": niche} for niche in brief["niches"]], limit=10
            ),
        }
    if brief.get("candidates") and "search" not in brief and brief.get("autonomous"):
        workflow.brief = {**brief, "search": niche_search.schedule(session, brief["candidates"])}


def expected_steps(workflow, tasks):
    """How many steps this campaign has in total, for the progress shown to the owner."""
    brief = workflow.brief
    if brief.get("purpose") == "strategy":
        planned = {"performance", "learning", "learning_review"}
    else:
        planned = {"research", "finance", "manager", "reviewer"}
        if not brief["niches"] or any(task.key == "niches" for task in tasks):
            planned.add("niches")
        if brief.get("purpose") != "research":
            planned |= {"product", "quality", "acceptance"}
            if not brief.get("generation"):
                planned |= {"order", "questions"}
        if "closing" in brief or (
            brief.get("autonomous") and workflow.status in {"running", "paused"}
        ):
            planned |= {"learning", "learning_review"}
    revised = max((task.revision for task in tasks), default=0)
    keys = {task.key for task in tasks} | planned
    if revised and "acceptance" not in {task.key for task in tasks}:
        keys = (keys - {"acceptance"}) | {f"quality-r{revised}", f"acceptance-r{revised}"}
    return len(keys)
