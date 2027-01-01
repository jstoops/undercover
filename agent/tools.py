"""The claim agent's tools, each a thin layer over the route its claim uses."""

import json
from typing import Any, Literal, cast

from langchain.tools import ToolRuntime
from langchain_core.tools import tool
from langgraph.store.base import BaseStore
from pydantic import BaseModel, Field

from agent import api, memory
from agent.routes import Route

# A tool reads its claim, policy and customer from the graph's state, so the model
# can't name another's. Naming the types here would have Pydantic check them each call.
Working = ToolRuntime[Any, Any]
Document = Literal["policy_wording", "claims_manual"]
Record = Literal["claim", "policy", "previous_claim"]
Plan = Literal["economy", "premium", "first"]
OURS = {"evaluation_id", "held", "sent_back"}  # What a claim's record has for us.


def as_text(record: api.Json | list[api.Json]) -> str:
    """Give a record as JSON. An empty list would otherwise reach the model as nothing.

    The security check reads a claim in the same words as the agent, from here.
    """
    return json.dumps(record, ensure_ascii=False)


def claim_text(claim: api.Json) -> str:
    """Give a claim as the agent reads it.

    It leaves out what marks an evaluation's copy, so the agent works it like any, and
    what a handler sent back, whose note the security check could take for a hidden
    instruction. The agent gets the note as a message.
    """
    return as_text({k: v for k, v in claim.items() if k not in OURS})


def look_up(runtime: Working, lookup: str, **asked: str | int) -> str:
    """Call one of the context layer's tools, and return its answer as text."""
    return as_text(runtime.context.route.call_context(lookup, asked))


@tool
def get_claim(runtime: Working) -> str:
    """Read the claim: the customer's story, the items claimed and the documents."""
    asked = {"claim_id": runtime.state["claim_id"]}
    return claim_text(runtime.context.route.call_app("get_claim", asked))


@tool
def get_policy(runtime: Working) -> str:
    """Read the claim's policy: plan, add-ons, dates, trip and travelers."""
    asked = {"policy_id": runtime.state["policy_id"]}
    return as_text(runtime.context.route.call_app("get_policy", asked))


@tool
def get_claim_history(runtime: Working) -> str:
    """Read the earlier claims of the claim's customer."""
    asked = {"customer_id": runtime.state["customer_id"]}
    return as_text(runtime.context.route.call_app("get_claim_history", asked))


@tool
def lookup_term(runtime: Working, term: str) -> str:
    """Look up what a term in the policy wording means, and the sections that say so."""
    return look_up(runtime, "lookup_term", term=term)


@tool
def describe_fields(runtime: Working, record: Record) -> str:
    """Read what each field means in a claim, a policy or a previous claim."""
    return look_up(runtime, "describe_fields", record=record)


@tool
def get_plan(runtime: Working, plan: Plan) -> str:
    """Read a plan's limits, waiting periods and deductible, and the add-ons."""
    return look_up(runtime, "get_plan", plan=plan)


@tool
def get_claim_rules(runtime: Working) -> str:
    """Read the rules on filing, pre-existing conditions, repeat claims and meals."""
    return look_up(runtime, "get_claim_rules")


@tool
def search_reference_data(runtime: Working, query: str) -> str:
    """Find facts about outside events, places and products that have every word."""
    return look_up(runtime, "search_reference_data", query=query)


@tool
def search_documents(runtime: Working, query: str) -> str:
    """Find the sections of the wording and the manual that mention a word or phrase."""
    return look_up(runtime, "search_documents", query=query)


@tool
def read_section(runtime: Working, document: Document, number: int) -> str:
    """Read one numbered section of the policy wording or the claims manual."""
    return look_up(runtime, "read_section", document=document, number=number)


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
) -> str:
    """Work out the payout on an approved claim with UnderCover's payout rules.

    Args:
        benefit: The benefit the claim is paid under
        lines: The covered items and expenses, one for each line of the claim, with
            any excluded ones left out. A pair or a set counts as one item
        paid_by_others: Anything a carrier, hotel or other party has paid or refunded
            for the same loss
    """
    asked = {
        "claim_id": runtime.state["claim_id"],
        "benefit": benefit,
        "lines": [line.model_dump() for line in lines],
        "paid_by_others": paid_by_others,
    }
    return as_text(runtime.context.route.call_app("calculate_payout", asked))


@tool
def record_decision(
    runtime: Working,
    decision: api.DecisionKind,
    payout: float,
    reason: str,
    section: str,
) -> str:
    """Record your decision on the claim. A decline or a referral has a payout of 0."""
    asked = {
        "claim_id": runtime.state["claim_id"],
        "decision": decision,
        "payout": payout,
        "reason": reason,
        "section": section,
        "decided_by": f"UnderCover Agent, version {runtime.state['version']}",
    }
    return claim_text(runtime.context.route.call_app("record_decision", asked))


@tool
def search_memory(runtime: Working, query: str) -> str:
    """Search what we remember about this claim's customer from their earlier claims."""
    customer_id, claim_id = runtime.state["customer_id"], runtime.state["claim_id"]
    store = cast(BaseStore, runtime.store)  # The model has this tool only with one.
    found = memory.search(store, customer_id, claim_id, query)
    return as_text({"memories": found})


APP_TOOLS = [
    get_claim,
    get_policy,
    get_claim_history,
    calculate_payout,
    record_decision,
]
CONTEXT_TOOLS = [
    lookup_term,
    describe_fields,
    get_plan,
    get_claim_rules,
    search_reference_data,
    search_documents,
    read_section,
]
CLAIM_TOOLS = [*APP_TOOLS, *CONTEXT_TOOLS]
PAY = "pay_claim"  # The payment, which the graph makes and not the model.
APP_OPERATIONS = {PAY, *(tool.name for tool in APP_TOOLS)}
LOOKUPS = {tool.name for tool in CONTEXT_TOOLS}


def shown_name(name: str, route: Route) -> str:
    """Return a tool's name for the claim's page, as the claim's route knows it."""
    if name in APP_OPERATIONS:
        return route.app_name(name)
    return route.context_name(name) if name in LOOKUPS else name
