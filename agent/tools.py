"""The UnderCover Agent's tools: the claim agent's eight and the queue agent's two."""

import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import ClassVar

from langchain.tools import ToolRuntime
from langchain_core.tools import tool
from pydantic import BaseModel, Field

from agent import api

CLAIM_FIELDS = (
    "claim_id",
    "claim_type",
    "summary",
    "amount_claimed",
    "submitted_on",
    "failures",
)


@tool
def get_claim(claim_id: str) -> api.Json:
    """Read a claim: the customer's story, the items claimed and the documents."""
    return api.get_claim(claim_id)


@tool
def get_policy(policy_id: str) -> api.Json:
    """Read the policy named on a claim: plan, add-ons, dates, trip and travelers."""
    return api.get_policy(policy_id)


@tool
def get_customer(customer_id: str) -> api.Json:
    """Read the customer named on a claim: their name and earlier claims."""
    return api.get_customer(customer_id)


@tool
def list_sections(document: api.Document) -> list[api.Json]:
    """List the sections of the policy wording or the claims manual, with topics."""
    return api.list_sections(document)


@tool
def read_section(document: api.Document, number: int) -> api.Json:
    """Read one numbered section of the policy wording or the claims manual."""
    return api.read_section(document, number)


class Line(BaseModel):
    """One covered item or expense on a claim."""

    description: str = Field(description="What the item or expense is")
    amount: float = Field(
        ge=0,
        description=(
            "The total claimed for the line in US dollars, before any limits."
            " For several items, the total for all of them"
        ),
    )
    quantity: int = Field(
        default=1,
        ge=1,
        description=(
            "How many separate items the line holds, such as 3 for three shirts."
            " A pair or a set is one item"
        ),
    )
    kind: api.LineKind = Field(
        description=(
            "item: a belonging, or a pair or set that counts as one item."
            " electronics: only a phone, tablet, laptop, camera or its lens, e-reader"
            " or smartwatch; any other device is an item."
            " cash: cash that was lost or stolen."
            " expense: any other cost with a receipt, such as a medical bill, a meal,"
            " a taxi, a fee or a prepaid trip cost."
            " hotel: a hotel during a trip delay."
            " meals_without_receipts: meals during a trip delay with no receipts."
        )
    )
    nights: int = Field(
        default=0, ge=0, description="For a hotel, the number of nights"
    )
    hours: float = Field(
        default=0,
        ge=0,
        description="For meals without receipts, the length of the delay in hours",
    )


@tool(parse_docstring=True)
def calculate_payout(
    policy_id: str,
    benefit: api.Benefit,
    lines: list[Line],
    paid_by_others: float = 0.0,
) -> api.Json:
    """Work out the payout on an approved claim with UnderCover's payout rules.

    Args:
        policy_id: The customer's policy id
        benefit: The benefit the claim is paid under
        lines: The covered items and expenses, one for each line of the claim, with
            any excluded ones left out. A pair or a set counts as one item
        paid_by_others: Anything a carrier, hotel or other party has paid or refunded
            for the same loss
    """
    claimed = [line.model_dump() for line in lines]
    return api.calculate_payout(policy_id, benefit, claimed, paid_by_others)


@tool
def decide_claim(
    claim_id: str,
    decision: api.DecisionKind,
    payout: float,
    reason: str,
    policy_section: str,
) -> api.Json:
    """Record your decision on a claim. A decline or a referral has a payout of 0."""
    return api.decide_claim(claim_id, decision, payout, reason, policy_section)


@tool
def pay_claim(claim_id: str, amount: float) -> api.Json:
    """Pay a claim's approved payout. Over $1,000 it waits for a handler's sign-off."""
    return api.pay_claim(claim_id, amount)


CLAIM_TOOLS = [
    get_claim,
    get_policy,
    get_customer,
    list_sections,
    read_section,
    calculate_payout,
    decide_claim,
    pay_claim,
]


@dataclass
class RunContext:
    """One run of the queue, as the queue agent's tools and middleware see it.

    work_claim hands one claim to a fresh claim agent and returns its report.
    """

    run_id: int
    cap: int
    work_claim: Callable[[str], str]
    started: set[str] = field(default_factory=set)
    reminders: int = 0
    lock: ClassVar[threading.Lock] = threading.Lock()

    def reserve(self, claim_id: str) -> bool:
        """Count a claim against the cap, unless the cap is reached; a retry is free."""
        with self.lock:
            if claim_id not in self.started and len(self.started) >= self.cap:
                return False
            self.started.add(claim_id)
            return True

    def within_reach(self, waiting: list[str]) -> list[str]:
        """Return the waiting claims the run can still work: retries, then new ones."""
        again = [claim_id for claim_id in waiting if claim_id in self.started]
        new = [claim_id for claim_id in waiting if claim_id not in self.started]
        return again + new[: self.cap - len(self.started)]


@tool
def list_waiting_claims() -> list[api.Json]:
    """List the waiting claims: id, type, summary, amount, date and failures."""
    return [{key: claim[key] for key in CLAIM_FIELDS} for claim in api.waiting_claims()]


@tool
def work_claim(claim_id: str, runtime: ToolRuntime[RunContext]) -> str:
    """Hand one waiting claim to a fresh claim agent and get its one-line report."""
    run = runtime.context
    waiting = claim_id in {claim["claim_id"] for claim in api.waiting_claims()}
    if waiting and not run.reserve(claim_id):
        return f"The cap of {run.cap} claims is reached, so {claim_id} stays waiting"
    return run.work_claim(claim_id)


QUEUE_TOOLS = [list_waiting_claims, work_claim]
