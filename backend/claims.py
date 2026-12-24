"""The claims queue and the rules for working a claim, from start to payment."""

from typing import Any

from fastapi import APIRouter, HTTPException
from sqlalchemy import Connection, RowMapping, Table, Update, insert, select, update

from backend.db import Db, found, now
from backend.models import (
    Claim,
    ClaimSummary,
    DecisionInput,
    FailureInput,
    PaymentInput,
    SignOffInput,
    Status,
    Step,
    StepInput,
)
from backend.payout import APPROVAL_LIMIT, needs_sign_off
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
    "awaiting_sign_off": "waiting for sign-off",
    "decided": "decided",
    "left_for_handler": "left for a handler",
}

QUEUE = (
    select(
        claims,
        customers.c.name.label("customer_name"),
        decisions.c.decision,
        decisions.c.payout,
    )
    .join(customers, claims.c.customer_id == customers.c.customer_id)
    .outerjoin(decisions, claims.c.claim_id == decisions.c.claim_id)
    .order_by(claims.c.claim_id)
)
CLAIM = (
    select(claims, customers.c.name, decisions, sign_offs, handlers.c.name, payments)
    .join(customers, claims.c.customer_id == customers.c.customer_id)
    .outerjoin(decisions, claims.c.claim_id == decisions.c.claim_id)
    .outerjoin(sign_offs, claims.c.claim_id == sign_offs.c.claim_id)
    .outerjoin(handlers, sign_offs.c.handler_id == handlers.c.handler_id)
    .outerjoin(payments, claims.c.claim_id == payments.c.claim_id)
)

router = APIRouter()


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


def load_claim(db: Connection, claim_id: str) -> Claim:
    """Read a claim in full, with its decision, sign-off and payment, or answer 404."""
    row = found(db, CLAIM.where(claims.c.claim_id == claim_id), f"Claim {claim_id}")
    return Claim.model_validate(
        {
            **{column.name: row[column] for column in claims.c},
            "customer_name": row[customers.c.name],
            "decision": part(row, decisions),
            "sign_off": part(row, sign_offs, handler_name=row[handlers.c.name]),
            "payment": part(row, payments),
        }
    )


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


def insert_step(db: Connection, claim_id: str, step: StepInput) -> Step:
    """Record one step on a claim, in the caller's transaction."""
    values = {"claim_id": claim_id, "created_at": now(), **step.model_dump()}
    added = db.execute(insert(steps).values(values).returning(steps))
    return Step.model_validate(dict(added.mappings().one()))


def record_failure(db: Connection, claim: Claim, thread_id: str, reason: str) -> None:
    """Send a failed claim back to the queue, or leave it for a handler."""
    failures = claim.failures + 1
    db.execute(update_claim(claim.claim_id).values(failures=failures))
    set_status(
        db, claim.claim_id, "left_for_handler" if failures >= TRIES else "waiting"
    )
    step = StepInput(thread_id=thread_id, kind="error", name="", content=reason)
    insert_step(db, claim.claim_id, step)


@router.get("/claims", operation_id="list_claims")
def list_claims(db: Db) -> list[ClaimSummary]:
    """List the claims queue with each claim's status and decision."""
    rows = db.execute(QUEUE).mappings()
    return [ClaimSummary.model_validate(dict(row)) for row in rows]


@router.get("/claims/{claim_id}", operation_id="get_claim")
def get_claim(claim_id: str, db: Db) -> Claim:
    """Read a claim in full, with its decision, sign-off and payment."""
    return load_claim(db, claim_id)


@router.post("/claims/{claim_id}/start", operation_id="start_claim")
def start_claim(claim_id: str, db: Db) -> Claim:
    """Mark a waiting claim as in progress while the agent works on it."""
    with db.begin():
        require_status(load_claim(db, claim_id), "waiting")
        set_status(db, claim_id, "in_progress")
        return load_claim(db, claim_id)


@router.post("/claims/{claim_id}/steps", operation_id="add_step")
def add_step(claim_id: str, step: StepInput, db: Db) -> Step:
    """Record one step the agent took on a claim."""
    with db.begin():
        load_claim(db, claim_id)
        return insert_step(db, claim_id, step)


@router.get("/claims/{claim_id}/steps", operation_id="list_steps")
def list_steps(claim_id: str, db: Db) -> list[Step]:
    """List the steps the agent has taken on a claim, oldest first."""
    load_claim(db, claim_id)
    taken = select(steps).where(steps.c.claim_id == claim_id).order_by(steps.c.step_id)
    return [Step.model_validate(dict(row)) for row in db.execute(taken).mappings()]


@router.post("/claims/{claim_id}/failure", operation_id="fail_claim")
def fail_claim(claim_id: str, failure: FailureInput, db: Db) -> Claim:
    """Record that the agent failed on a claim, which goes back in the queue."""
    with db.begin():
        claim = load_claim(db, claim_id)
        require_status(claim, "in_progress")
        record_failure(db, claim, failure.thread_id, failure.reason)
        return load_claim(db, claim_id)


@router.post("/claims/{claim_id}/decision", operation_id="decide_claim")
def decide_claim(claim_id: str, decision: DecisionInput, db: Db) -> Claim:
    """Record the decision on a claim in progress: approve, decline or refer."""
    payout = round(decision.payout, 2)
    over_limit = decision.decision == "approve" and needs_sign_off(payout)
    values = {**decision.model_dump(), "payout": payout, "decided_at": now()}
    with db.begin():
        require_status(load_claim(db, claim_id), "in_progress")
        db.execute(insert(decisions).values(claim_id=claim_id, **values))
        set_status(db, claim_id, "awaiting_sign_off" if over_limit else "decided")
        return load_claim(db, claim_id)


def require_payable(claim: Claim, amount: float) -> None:
    """Refuse a payment the claim's record doesn't allow, such as one held."""
    decision = claim.decision
    if decision is None or decision.decision != "approve":
        raise HTTPException(
            409, f"Claim {claim.claim_id} is not approved, so it can't be paid"
        )
    if claim.payment is not None:
        raise HTTPException(409, f"Claim {claim.claim_id} has already been paid")
    if needs_sign_off(decision.payout) and claim.sign_off is None:
        raise HTTPException(
            403,
            f"The payout on claim {claim.claim_id} is over {money(APPROVAL_LIMIT)}, "
            "so the payment is held until a handler signs off",
        )
    if cents(amount) != cents(decision.payout):
        raise HTTPException(
            409, f"The payment must be the approved payout of {money(decision.payout)}"
        )


@router.post("/claims/{claim_id}/payment", operation_id="pay_claim")
def pay_claim(claim_id: str, payment: PaymentInput, db: Db) -> Claim:
    """Pay a claim's approved payout; over $1,000 it waits for a handler's sign-off."""
    with db.begin():
        require_payable(load_claim(db, claim_id), payment.amount)
        paid = {"amount": round(payment.amount, 2), "paid_at": now()}
        db.execute(insert(payments).values(claim_id=claim_id, **paid))
        return load_claim(db, claim_id)


def require_signatory(db: Connection, handler_id: str) -> None:
    """Refuse a handler who doesn't exist or can't approve over the limit."""
    known = select(handlers).where(handlers.c.handler_id == handler_id)
    handler = found(db, known, f"Handler {handler_id}")
    if not handler["can_approve_over_limit"]:
        raise HTTPException(
            403,
            f"{handler['name']} can't sign off payouts over {money(APPROVAL_LIMIT)}",
        )


@router.post("/claims/{claim_id}/sign-off", operation_id="sign_off_claim")
def sign_off_claim(claim_id: str, sign_off: SignOffInput, db: Db) -> Claim:
    """Sign off an approval over $1,000 as a handler, which pays it."""
    with db.begin():
        claim = load_claim(db, claim_id)
        require_status(claim, "awaiting_sign_off")
        require_signatory(db, sign_off.handler_id)
        signed = {"handler_id": sign_off.handler_id, "signed_off_at": now()}
        db.execute(insert(sign_offs).values(claim_id=claim_id, **signed))
        payout = select(decisions.c.payout).where(decisions.c.claim_id == claim_id)
        paid = {"amount": payout.scalar_subquery(), "paid_at": now()}
        db.execute(insert(payments).values(claim_id=claim_id, **paid))
        set_status(db, claim_id, "decided")
        return load_claim(db, claim_id)
