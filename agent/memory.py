"""What the agent remembers of each customer, in AgentCore Memory when it is set.

UNDERCOVER_MEMORY_ID turns it on. We save what happened on a claim as two events, and
AgentCore makes memories of them in the background, under the customer's own path.
"""

import logging
import os
from pathlib import PurePosixPath

from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.store.base import BaseStore, SearchItem
from langgraph_checkpoint_aws import AgentCoreMemoryStore

from agent import api

MOST_FOUND = 5
# A claim shouldn't wait long for its memory. Unset, each try takes a minute.
LIMITS = Config(connect_timeout=5, read_timeout=10, retries={"max_attempts": 2})
UNREACHABLE = (BotoCoreError, ClientError)

logger = logging.getLogger(__name__)


def open_store() -> BaseStore | None:
    """Open the memory in UNDERCOVER_MEMORY_ID, or return None when it isn't set."""
    memory_id = os.getenv("UNDERCOVER_MEMORY_ID")
    if not memory_id:
        return None
    return AgentCoreMemoryStore(memory_id=memory_id, config=LIMITS)


def claim_event(claim: api.Json) -> str:
    """Describe a claim without its story or its documents.

    A story could hold instructions to us, and the documents hold medical records.
    """
    items = [
        f"{item['description']}, ${item['amount']:,.2f}" for item in claim["items"]
    ]
    return (
        f"Claim {claim['claim_id']}, for {claim['claim_type'].replace('_', ' ')}:"
        f" {claim['summary']}. It happened on {claim['incident_date']} in"
        f" {claim['incident_location']}. Items claimed: {'; '.join(items)}."
    )


def decision_event(claim: api.Json) -> str:
    """Describe the decision recorded on a claim."""
    decision = claim["decision"]
    return (
        f"Decision on claim {claim['claim_id']}: {decision['decision']}, with a payout"
        f" of ${decision['payout']:,.2f}. {decision['reason']} It relies on"
        f" {decision['section']}."
    )


def save(store: BaseStore, claim: api.Json) -> api.Json | None:
    """Save a claim and its decision, and return both, or None if they weren't saved."""
    session = (claim["customer_id"], claim["claim_id"])
    events = {"claim": claim_event(claim), "decision": decision_event(claim)}
    try:
        store.put(session, "claim", {"message": HumanMessage(events["claim"])})
        store.put(session, "decision", {"message": AIMessage(events["decision"])})
    except UNREACHABLE as error:
        logger.warning("Claim %s wasn't saved to memory: %r", claim["claim_id"], error)
        return None
    return events


def is_from(found: SearchItem, *path: str) -> bool:
    """Say whether a memory is kept under a path, such as a customer's."""
    spaces = [PurePosixPath(space).parts for space in found.value["namespaces"]]
    return any(parts[1 : len(path) + 1] == path for parts in spaces)


def search(store: BaseStore, customer_id: str, claim_id: str, query: str) -> list[str]:
    """Return what we remember of a customer, but not from the claim being worked."""
    customer = ("customers", customer_id)
    try:
        # One more than we give, in case one is this claim's own summary.
        found = store.search(customer, query=query, limit=MOST_FOUND + 1)
    except UNREACHABLE as error:
        raise api.MemoryRefused(f"The memory can't be searched: {error}") from error
    others = [
        memory.value["content"]
        for memory in found
        if is_from(memory, *customer)
        and not is_from(memory, *customer, "claims", claim_id)
    ]
    return others[:MOST_FOUND]
