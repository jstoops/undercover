"""The claims queue and the rules for working a claim, from start to payment."""

from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import (
    ColumnElement,
    Connection,
    RowMapping,
    Select,
    Table,
    Update,
    delete,
    insert,
    select,
    update,
)

from backend import agent_service
from backend.auth import AGENT_ONLY, AGENT_OR_HANDLER, HANDLER_ONLY, Senior
from backend.db import Db, StatementDb, found, now, on_own_connection, one
from backend.documents import version_in_force
from backend.heartbeat import heard, is_heard
from backend.models import (
    RECORDS,
    Claim,
    ClaimSummary,
    Decision,
    DecisionInput,
    FailureInput,
    Handler,
    Heard,
    PaymentInput,
    SendBackInput,
    SentBack,
    StartInput,
    Status,
    Step,
    StepInput,
    TakeInput,
)
from backend.payout import latest_calculation, needs_sign_off
from backend.settings import current_settings
from backend.spending import why_no_claim
from backend.tables import (
    claims,
    customers,
    decisions,
    handlers,
    payments,
    sign_offs,
    steps,
)

TRIES = 2
STATUS_TEXT: dict[Status, str] = {
    "waiting": "waiting",
    "in_progress": "in progress",
    "waiting_for_sign_off": "waiting for sign-off",
    "sent_back": "sent back to the agent",
    "decided": "decided",
    "left_for_handler": "left for a handler",
}

SUMMARY = (
    select(
        claims,
        customers.c.name.label("customer_name"),
        decisions.c.decision,
        decisions.c.payout,
    )
    .join(customers, claims.c.customer_id == customers.c.customer_id)
    .outerjoin(decisions, claims.c.claim_id == decisions.c.claim_id)
)
CLAIM = (
    select(claims, customers.c.name, decisions, sign_offs, handlers.c.name, payments)
    .join(customers, claims.c.customer_id == customers.c.customer_id)
    .outerjoin(decisions, claims.c.claim_id == decisions.c.claim_id)
    .outerjoin(sign_offs, claims.c.claim_id == sign_offs.c.claim_id)
    .outerjoin(handlers, sign_offs.c.handler_id == handlers.c.handler_id)
    .outerjoin(payments, claims.c.claim_id == payments.c.claim_id)
)

agent_routes = APIRouter(dependencies=AGENT_ONLY)
shared_routes = APIRouter(dependencies=AGENT_OR_HANDLER)
handler_routes = APIRouter(dependencies=HANDLER_ONLY)


def cents(amount: float) -> int:
    """Return an amount in whole cents, so amounts compare exactly."""
    return round(amount * 100)


def money(amount: float) -> str:
    """Show an amount in US dollars, such as $1,250.00."""
    return f"${amount:,.2f}"


def part(row: RowMapping, table: Table, **more: Any) -> dict[str, Any] | None:
    """Return one table's columns from a joined row, or None when it has no row."""
    if row[table.c.claim_id] is None:
        return None
    return {column.name: row[column] for column in table.c} | more


def claim_summaries() -> Select[Any]:
    """Select each claim as the queue shows it, for a caller to filter and order."""
    return SUMMARY


def in_queue() -> ColumnElement[bool]:
    """Match our customers' claims, and not an evaluation's copies."""
    return claims.c.evaluation_id.is_(None)


def to_work() -> ColumnElement[bool]:
    """Match the claims a dispatch works, which no resume is already working."""
    left = (claims.c.status == "in_progress") & (
        claims.c.heard_at.is_(None) | ~heard(claims.c.heard_at)
    )
    return in_queue() & (claims.c.status.in_(["waiting", "sent_back"]) | left)


def add_copies(db: Connection, run_id: int, copies: list[dict[str, Any]]) -> None:
    """Add an evaluation's claims, each as its customer submitted it, still waiting.

    The caller has given each its new id, in the caller's transaction.
    """
    db.execute(insert(claims).values(evaluation_id=run_id), copies)


def load_claim(db: Connection, claim_id: str) -> Claim:
    """Read a claim in full, with its decision, sign-off and payment, or answer 404."""
    row = found(db, CLAIM.where(claims.c.claim_id == claim_id), f"Claim {claim_id}")
    return Claim.model_validate(
        {
            **{column.name: row[column] for column in claims.c},
            "customer_name": row[customers.c.name],
            "held": row[claims.c.status] == "in_progress"
            and is_heard(row[claims.c.heard_at]),
            "decision": part(row, decisions),
            "sign_off": part(row, sign_offs, handler_name=row[handlers.c.name]),
            "payment": part(row, payments),
        }
    )


def lock_claim(db: Connection, claim_id: str) -> Claim:
    """Read a claim to change it, holding others off until the transaction ends.

    An update that changes nothing holds the claim on Postgres and SQLite alike, where
    SQLite would ignore a SELECT ... FOR UPDATE.
    """
    db.execute(update_claim(claim_id).values(failures=claims.c.failures))
    return load_claim(db, claim_id)


def require_status(claim: Claim, *allowed: Status) -> None:
    """Answer 409 unless the claim is in one of the allowed states."""
    if claim.status not in allowed:
        raise HTTPException(
            409, f"Claim {claim.claim_id} is {STATUS_TEXT[claim.status]}"
        )


def update_claim(claim_id: str) -> Update:
    """Start an update of one claim."""
    return update(claims).where(claims.c.claim_id == claim_id)


def set_status(db: Connection, claim_id: str, status: Status) -> None:
    """Move a claim to a new status, in the caller's transaction."""
    db.execute(update_claim(claim_id).values(status=status))


def insert_steps(db: Connection, claim_id: str, taken: list[StepInput]) -> list[Step]:
    """Record steps on a claim in their order, in the caller's transaction."""
    common = {"claim_id": claim_id, "created_at": now()}
    added = db.execute(
        insert(steps).returning(steps, sort_by_parameter_order=True),
        [common | step.model_dump() for step in taken],
    )
    return [Step.model_validate(dict(row)) for row in added.mappings()]


@handler_routes.get("/claims", operation_id="list_claims")
def list_claims(db: StatementDb) -> list[ClaimSummary]:
    """List the claims queue with each claim's status and decision."""
    queue = claim_summaries().where(in_queue()).order_by(claims.c.claim_id)
    rows = db.execute(queue).mappings()
    return [ClaimSummary.model_validate(dict(row)) for row in rows]


@shared_routes.get("/claims/{claim_id}", operation_id="get_claim")
def get_claim(claim_id: str, db: StatementDb) -> Claim:
    """Read a claim in full, with its decision, sign-off and payment."""
    return load_claim(db, claim_id)


@agent_routes.post("/claims/{claim_id}/start", operation_id="start_claim")
def start_claim(claim_id: str, start: StartInput, db: Db) -> Claim:
    """Mark a waiting claim as in progress, on the agent's thread for this try."""
    with db.begin():
        claim = lock_claim(db, claim_id)
        require_status(claim, "waiting")
        if claim.evaluation_id and (why := why_no_claim(db, claim.evaluation_id)):
            raise HTTPException(409, why)
        fresh = {"thread_id": start.thread_id, "heard_at": None}
        db.execute(update_claim(claim_id).values(fresh))
        set_status(db, claim_id, "in_progress")
        return load_claim(db, claim_id)


@agent_routes.post("/claims/{claim_id}/take", operation_id="take_claim")
def take_claim(claim_id: str, taking: TakeInput, db: Db) -> Claim:
    """Take a claim a handler sent back, and hold it if this is to resume it."""
    with db.begin():
        require_status(lock_claim(db, claim_id), "sent_back")
        heard_at = now() if taking.resumes else None
        db.execute(update_claim(claim_id).values(heard_at=heard_at))
        set_status(db, claim_id, "in_progress")
        return load_claim(db, claim_id)


@agent_routes.post("/claims/{claim_id}/heard", operation_id="keep_claim")
def keep_claim(claim_id: str, db: StatementDb) -> Heard:
    """Note that the agent is still working on a claim it resumed."""
    word = Heard(heard_at=now())
    held = update_claim(claim_id).where(claims.c.heard_at.is_not(None))
    db.execute(held.values(word.model_dump()))
    return word


@agent_routes.post("/claims/{claim_id}/steps", operation_id="add_step")
def add_step(claim_id: str, step: StepInput, db: StatementDb) -> Step:
    """Record one step the agent took on a claim."""
    load_claim(db, claim_id)
    return insert_steps(db, claim_id, [step])[0]


@handler_routes.get("/claims/{claim_id}/steps", operation_id="list_steps")
def list_steps(claim_id: str, db: StatementDb) -> list[Step]:
    """List the steps the agent has taken on a claim, oldest first."""
    load_claim(db, claim_id)
    taken = select(steps).where(steps.c.claim_id == claim_id).order_by(steps.c.step_id)
    return [Step.model_validate(dict(row)) for row in db.execute(taken).mappings()]


@agent_routes.post("/claims/{claim_id}/failure", operation_id="fail_claim")
def fail_claim(claim_id: str, failure: FailureInput, db: Db) -> Claim:
    """Record that the agent failed on a claim, which goes back in the queue."""
    with db.begin():
        claim = lock_claim(db, claim_id)
        require_status(claim, "in_progress")
        if claim.decision is not None:
            raise HTTPException(409, f"Claim {claim_id} already has a decision")
        failures = claim.failures + 1
        db.execute(update_claim(claim_id).values(failures=failures))
        set_status(db, claim_id, "left_for_handler" if failures >= TRIES else "waiting")
        error = StepInput(
            thread_id=failure.thread_id, kind="error", name="", content=failure.reason
        )
        insert_steps(db, claim_id, [error])
        return load_claim(db, claim_id)


@agent_routes.post("/claims/{claim_id}/decision", operation_id="record_decision")
def record_decision(claim_id: str, decision: DecisionInput, db: Db) -> Claim:
    """Record the decision on a claim in progress; repeating it changes nothing."""
    payout = round(decision.payout, 2)
    values = {**decision.model_dump(exclude={"decided_by"}), "payout": payout}
    with db.begin():
        claim = lock_claim(db, claim_id)
        if claim.decision and claim.decision.model_dump(include=set(values)) == values:
            return claim
        require_undecided(claim)
        limit = current_settings(db).approval_limit
        record = {
            **values,
            "claim_id": claim_id,
            "calculation": calculation_behind(db, claim, decision),
            "decided_by": decision.decided_by,
            "decided_at": now(),
            "manual_version": version_in_force(db, "claims_manual"),
            "approval_limit": limit,
        }
        db.execute(insert(decisions).values(record))
        if decision.decision != "approve":
            set_status(db, claim_id, "decided")
        elif needs_sign_off(payout, limit):
            set_status(db, claim_id, "waiting_for_sign_off")
        return load_claim(db, claim_id)


def require_undecided(claim: Claim) -> None:
    """Refuse a decision unless the claim is in progress with none recorded yet."""
    if claim.decision is not None:
        raise HTTPException(
            409,
            f"Claim {claim.claim_id} already has a decision, {claim.decision.decision}"
            f" {money(claim.decision.payout)}, and only a handler can send it back",
        )
    require_status(claim, "in_progress")


def calculation_behind(
    db: Connection, claim: Claim, decision: DecisionInput
) -> dict[str, Any] | None:
    """Return this try's calculation of an approval's payout, or refuse the approval."""
    if decision.decision != "approve":
        return None
    made = latest_calculation(db, claim.thread_id)
    if made is None:
        raise HTTPException(
            422, f"{RECORDS}: an approval needs a calculation of its payout"
        )
    if cents(made.payout) != cents(decision.payout):
        raise HTTPException(
            422,
            f"{RECORDS}: the payout of {money(decision.payout)} isn't the"
            f" calculation's, which is {money(made.payout)}",
        )
    return made.model_dump()


def approval(claim: Claim) -> Decision:
    """Return a claim's approval, or refuse to pay a claim that has none."""
    if claim.decision is None or claim.decision.decision != "approve":
        raise HTTPException(
            409, f"Claim {claim.claim_id} is not approved, so it can't be paid"
        )
    return claim.decision


def require_payable(claim: Claim, amount: float) -> None:
    """Refuse a payment the claim's record doesn't allow, such as one still held."""
    decision = approval(claim)
    if claim.status == "waiting_for_sign_off":
        raise HTTPException(
            403, f"Claim {claim.claim_id} is held until a handler signs it off"
        )
    if cents(amount) != cents(decision.payout):
        raise HTTPException(
            422, f"The payment must be the approved payout of {money(decision.payout)}"
        )


def add_payment(
    db: Connection, claim_id: str, amount: float, **signed_off: str
) -> None:
    """Pay a claim, which decides it, in the caller's transaction."""
    paid = {"claim_id": claim_id, "amount": round(amount, 2), "paid_at": now()}
    db.execute(insert(payments).values(paid | signed_off))
    set_status(db, claim_id, "decided")


def hold(db: Connection, claim_id: str, **why: Any) -> None:
    """Have a handler sign off an approval, in the caller's transaction."""
    db.execute(update(decisions).where(decisions.c.claim_id == claim_id).values(why))
    set_status(db, claim_id, "waiting_for_sign_off")


def hold_under_limit(db: Connection, claim_id: str, limit: float) -> None:
    """Have a handler sign off an approval, if the limit fell below it before it paid.

    Nobody would otherwise be asked, since the payment is refused from then on.
    """
    if one(db, select(claims).where(claims.c.claim_id == claim_id)) is None:
        return
    claim = lock_claim(db, claim_id)
    if claim.status != "in_progress" or claim.decision is None:
        return
    if needs_sign_off(claim.decision.payout, limit):
        hold(db, claim_id, approval_limit=limit)


@agent_routes.post("/claims/{claim_id}/payment", operation_id="pay_claim")
def pay_claim(claim_id: str, payment: PaymentInput, db: Db) -> Claim:
    """Pay an approved payout, up to the approval limit; a repeat does nothing."""
    with db.begin():
        limit = current_settings(db).approval_limit
        if not needs_sign_off(payment.amount, limit):
            claim = lock_claim(db, claim_id)
            require_payable(claim, payment.amount)
            if claim.payment is None:
                add_payment(db, claim_id, payment.amount)
            return load_claim(db, claim_id)
        hold_under_limit(db, claim_id, limit)
    # The answer is the same for any claim, even one that doesn't exist.
    raise HTTPException(
        403, f"A payment over {money(limit)} needs a handler's sign-off"
    )


@agent_routes.post("/claims/{claim_id}/hold", operation_id="hold_payment")
def hold_payment(claim_id: str, db: Db) -> Claim:
    """Leave a payment the Gateway refused to a handler; a repeat does nothing."""
    with db.begin():
        claim = lock_claim(db, claim_id)
        if approval(claim).held_for is None or claim.payment:
            require_status(claim, "in_progress")
            hold(db, claim_id, held_for="gateway")
        return load_claim(db, claim_id)


def require_answerable(claim: Claim) -> None:
    """Refuse a handler's answer on a claim that isn't waiting for one."""
    if claim.evaluation_id is not None:
        raise HTTPException(
            409,
            f"Claim {claim.claim_id} is an evaluation's copy, so no handler answers it",
        )
    require_status(claim, "waiting_for_sign_off")


def sign_off(db: Connection, claim_id: str, handler: Handler) -> Claim:
    """Record a handler's sign-off of a held payout, and pay it, in one transaction."""
    with db.begin():
        claim = lock_claim(db, claim_id)
        require_answerable(claim)
        payout, who, when = approval(claim).payout, handler.handler_id, now()
        signed = {"claim_id": claim_id, "handler_id": who, "signed_off_at": when}
        db.execute(insert(sign_offs).values(signed))
        add_payment(db, claim_id, payout, signed_off_by=who, signed_off_at=when)
        return load_claim(db, claim_id)


def send_back(db: Connection, claim_id: str, note: str, handler: Handler) -> Claim:
    """Keep a held decision with a handler's note, and clear it, in one transaction."""
    with db.begin():
        claim = lock_claim(db, claim_id)
        require_answerable(claim)
        sent = SentBack(
            **approval(claim).model_dump(),
            note=note,
            sent_back_by=handler.name,
            sent_back_at=now(),
        )
        every = [earlier.model_dump() for earlier in (*claim.sent_back, sent)]
        db.execute(update_claim(claim_id).values(sent_back=every))
        db.execute(delete(decisions).where(decisions.c.claim_id == claim_id))
        said = StepInput(
            thread_id=claim.thread_id or "",
            kind="sent_back",
            name=handler.name,
            content=note,
        )
        insert_steps(db, claim_id, [said])
        set_status(db, claim_id, "sent_back")
        return load_claim(db, claim_id)


@handler_routes.post("/claims/{claim_id}/sign-off", operation_id="sign_off_claim")
async def sign_off_claim(claim_id: str, handler: Senior) -> Claim:
    """Sign off a held payout as the signed-in handler, pay it, and tell the agent."""
    claim = await on_own_connection(sign_off, claim_id, handler)
    await run_in_threadpool(agent_service.resume_claim, claim_id)
    return claim


@handler_routes.post("/claims/{claim_id}/send-back", operation_id="send_back_claim")
async def send_back_claim(
    claim_id: str, asked: SendBackInput, handler: Senior
) -> Claim:
    """Send a held decision back to the agent with the signed-in handler's note."""
    claim = await on_own_connection(send_back, claim_id, asked.note, handler)
    await run_in_threadpool(agent_service.resume_claim, claim_id)
    return claim
