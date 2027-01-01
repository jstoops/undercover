"""What the claim agent's graph keeps for a claim, and what each run of it is given."""

from dataclasses import dataclass
from typing import Annotated, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages

from agent.routes import Route


class ClaimState(TypedDict):
    """What the graph keeps for one claim."""

    messages: Annotated[list[AnyMessage], add_messages]
    claim_id: str
    policy_id: str
    customer_id: str
    version: int  # The version whose instructions the thread began with.
    can_pause: bool  # Nobody signs off an evaluation's copy, so it never waits.
    instructions_found: str | None  # The security check's reason, when it found any.
    status: str
    decision: str | None
    payout: float


@dataclass(frozen=True)
class Work:
    """The stretch of work a graph runs in, which isn't saved with its state."""

    work_id: int
    route: Route
