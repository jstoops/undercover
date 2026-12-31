"""The payout rules for an approved claim, and what needs a handler's sign-off.

The rules come from section 10 of the policy wording, the plans that seeding loads into
the database and sections 6, 7 and 10 of the claims manual.
"""

from dataclasses import dataclass
from math import ceil, inf
from typing import Any, Self

from fastapi import APIRouter
from sqlalchemy import Connection, insert, select

from backend.auth import AGENT_ONLY
from backend.db import StatementDb, found, one, read_json
from backend.models import (
    Benefit,
    Calculation,
    Line,
    Payout,
    PayoutInput,
    PayoutStep,
    Policy,
)
from backend.settings import current_settings
from backend.tables import calculations, claims, payout_rules, policies

COMPANY = read_json("company.json")

MEALS_PER_TRAVELER_PER_DAY: float = COMPANY["meal_allowance_without_receipts"]["amount"]
CASH_LIMIT = 100.0
HOTEL_NIGHT_LIMIT = 350.0

BENEFIT_MAXIMUM: dict[Benefit, str] = {
    "trip_cancellation": "trip_cancellation_max",
    "trip_interruption": "trip_cancellation_max",
    "trip_delay": "trip_delay_max",
    "baggage_delay": "baggage_delay_max",
    "baggage": "baggage_max",
    "passport": "passport_max",
    "emergency_medical": "emergency_medical_max",
}

agent_routes = APIRouter(dependencies=AGENT_ONLY)


@dataclass(frozen=True)
class PayoutRules:
    """What policy administration sets for each plan and add-on."""

    plans: dict[str, dict[str, Any]]
    electronics_plus_limit: float
    deductible_applies_to: list[Benefit]

    @classmethod
    def load(cls, db: Connection) -> Self:
        """Read the rules that seeding loaded."""
        rows = db.execute(select(payout_rules.c.name, payout_rules.c.rule))
        rules = {name: rule for name, rule in rows}
        add_ons = {add_on["add_on"]: add_on for add_on in rules["add_ons"]}
        electronics = add_ons["electronics_plus"]["electronics_per_item_limit"]
        return cls(
            plans={plan["plan"]: plan for plan in rules["plans"]},
            electronics_plus_limit=electronics,
            deductible_applies_to=rules["deductible_applies_to"],
        )


def needs_sign_off(payout: float, approval_limit: float) -> bool:
    """Say whether a payout is over the limit, so a handler must sign it off."""
    return payout > approval_limit


def step(description: str, amount: float) -> PayoutStep:
    """Make one line of the calculation, rounded to the cent."""
    return PayoutStep(step=description, amount=round(amount, 2))


def limit_for(line: Line, policy: Policy, rules: PayoutRules) -> float:
    """Return the most UnderCover pays for one line, or infinity with no limit."""
    item_limit = rules.plans[policy.plan]["per_item_limit"]
    travelers = len(policy.travelers)
    match line.kind:
        case "item":
            return item_limit * line.quantity
        case "electronics":
            if "electronics_plus" in policy.add_ons:
                item_limit = rules.electronics_plus_limit
            return item_limit * line.quantity
        case "hotel":
            return HOTEL_NIGHT_LIMIT * ceil(travelers / 2) * line.nights
        case "meals_without_receipts":
            return MEALS_PER_TRAVELER_PER_DAY * travelers * ceil(line.hours / 24)
        case _:
            return inf


def eligible_amount(line: Line, policy: Policy, rules: PayoutRules) -> PayoutStep:
    """Return the amount claimed for a line, or its limit if that is lower."""
    limit = limit_for(line, policy, rules)
    if line.amount > limit:
        return step(f"{line.description}, limited to ${limit:,.2f}", limit)
    return step(line.description, line.amount)


def benefit_maximum(policy: Policy, benefit: Benefit, rules: PayoutRules) -> float:
    """Return the most the plan pays; cancellations are also capped at the trip cost."""
    maximum = rules.plans[policy.plan][BENEFIT_MAXIMUM[benefit]]
    if benefit in ("trip_cancellation", "trip_interruption"):
        return min(maximum, policy.trip.trip_cost)
    return maximum


def work_out_payout(
    policy: Policy, claimed: PayoutInput, rules: PayoutRules, approval_limit: float
) -> Payout:
    """Work out a payout step by step, following section 10 of the policy wording."""
    calculation = [
        eligible_amount(line, policy, rules)
        for line in claimed.lines
        if line.kind != "cash"
    ]
    cash = sum(line.amount for line in claimed.lines if line.kind == "cash")
    if cash:
        limited = min(cash, CASH_LIMIT)
        calculation.append(step(f"Cash, up to ${CASH_LIMIT:,.0f} in all", limited))
    total = sum(entry.amount for entry in calculation)

    if claimed.paid_by_others:
        calculation.append(
            step("Less what others have paid or refunded", -claimed.paid_by_others)
        )
        total -= claimed.paid_by_others

    if claimed.benefit in rules.deductible_applies_to and total > 0:
        deductible = min(rules.plans[policy.plan]["deductible"], total)
        if deductible:
            calculation.append(step("Less the deductible", -deductible))
            total -= deductible

    maximum = benefit_maximum(policy, claimed.benefit, rules)
    if total > maximum:
        over = f"Less the amount over the maximum of ${maximum:,.0f}"
        calculation.append(step(over, maximum - total))
        total = maximum

    if total < 0:
        calculation.append(step("Nothing is left to pay", -total))
        total = 0.0

    payout = round(total, 2)
    return Payout(
        calculation=calculation,
        payout=payout,
        needs_sign_off=needs_sign_off(payout, approval_limit),
    )


def latest_calculation(db: Connection, thread_id: str | None) -> Calculation | None:
    """Return the last calculation made on a thread, which is one try at a claim."""
    made = select(calculations).where(calculations.c.thread_id == thread_id)
    row = one(db, made.order_by(calculations.c.calculation_id.desc()).limit(1))
    return Calculation.model_validate(dict(row)) if row else None


@agent_routes.post("/claims/{claim_id}/payout", operation_id="calculate_payout")
def calculate_payout(claim_id: str, claimed: PayoutInput, db: StatementDb) -> Payout:
    """Work out the payout on an approved claim, and keep it for the claim's record."""
    limit = current_settings(db).approval_limit
    query = select(policies, claims.c.thread_id).join(
        claims, claims.c.policy_id == policies.c.policy_id
    )
    held = found(db, query.where(claims.c.claim_id == claim_id), f"Claim {claim_id}")
    policy = Policy.model_validate(dict(held))
    result = work_out_payout(policy, claimed, PayoutRules.load(db), limit)
    if thread_id := held["thread_id"]:
        made = {"lines": result.model_dump()["calculation"], "payout": result.payout}
        db.execute(insert(calculations).values(thread_id=thread_id, **made))
    return result
