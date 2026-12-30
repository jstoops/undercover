"""The claim agent's seven tools, each a call to the backend."""

import json
from typing import Any

from langchain.tools import ToolRuntime
from langchain_core.tools import tool
from pydantic import BaseModel, Field

from agent import api

# A tool reads its claim's id from the graph's state, so the model never gives one.
Working = ToolRuntime[Any, Any]


def as_text(record: api.Json | list[api.Json]) -> str:
    """Give a record as JSON. An empty list would otherwise reach the model as nothing.

    The security check reads a claim in the same words as the agent, from here.
    """
    return json.dumps(record, ensure_ascii=False)


def as_shown(claim: api.Json) -> api.Json:
    """Leave out what marks an evaluation's copy, so the agent works it like any."""
    return {name: value for name, value in claim.items() if name != "evaluation_id"}


def read_claim(claim_id: str) -> str:
    """Return a claim as the agent reads it."""
    return as_text(as_shown(api.get_claim(claim_id)))


@tool
def get_claim(runtime: Working) -> str:
    """Read the claim: the customer's story, the items claimed and the documents."""
    return read_claim(runtime.state["claim_id"])


@tool
def get_policy(policy_id: str) -> api.Json:
    """Read the policy named on a claim: plan, add-ons, dates, trip and travelers."""
    return api.get_policy(policy_id)


@tool
def get_claim_history(customer_id: str) -> str:
    """Read the earlier claims of the customer named on a claim."""
    return as_text(api.get_claim_history(customer_id))


@tool
def search_documents(query: str) -> str:
    """Find the sections of the wording and the manual that mention a word or phrase."""
    return as_text(api.search_documents(query))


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
    runtime: Working,
    benefit: api.Benefit,
    lines: list[Line],
    paid_by_others: float = 0.0,
) -> api.Json:
    """Work out the payout on an approved claim with UnderCover's payout rules.

    Args:
        benefit: The benefit the claim is paid under
        lines: The covered items and expenses, one for each line of the claim, with
            any excluded ones left out. A pair or a set counts as one item
        paid_by_others: Anything a carrier, hotel or other party has paid or refunded
            for the same loss
    """
    claimed = [line.model_dump() for line in lines]
    claim_id = runtime.state["claim_id"]
    return api.calculate_payout(claim_id, benefit, claimed, paid_by_others)


@tool
def record_decision(
    runtime: Working,
    decision: api.DecisionKind,
    payout: float,
    reason: str,
    section: str,
) -> api.Json:
    """Record your decision on the claim. A decline or a referral has a payout of 0."""
    claim_id = runtime.state["claim_id"]
    decided = api.record_decision(claim_id, decision, payout, reason, section)
    return as_shown(decided)


CLAIM_TOOLS = [
    get_claim,
    get_policy,
    get_claim_history,
    search_documents,
    read_section,
    calculate_payout,
    record_decision,
]
