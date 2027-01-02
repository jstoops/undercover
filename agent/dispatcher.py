"""The dispatcher: works a run's claims, up to N claim agents at once, with no model."""

from typing import Any, TypedDict, cast

from langchain_core.exceptions import ModelRateLimitError, ModelTimeoutError
from langchain_core.runnables import RunnableConfig
from langgraph.errors import NodeError
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import RetryPolicy, Send

from agent import api
from agent.harness import ClaimAgent, OutOfCredit

# Waits of about 10, 20 and 40 seconds outlast a limit that resets each minute.
FIRST_WAIT = 10.0
TRIES = 4


class Dispatch(TypedDict):
    """What the dispatcher keeps for one run."""

    run_id: int
    run: api.Json


class ClaimToWork(TypedDict):
    """What the dispatcher sends to each claim agent."""

    claim_id: str
    run: api.Json


def list_claims(state: Dispatch) -> dict[str, api.Json]:
    """Read the run, with the claims to work."""
    return {"run": api.get_run(state["run_id"])}


def fan_out(state: Dispatch) -> list[Send]:
    """Send each claim to a claim agent."""
    run = state["run"]
    return [
        Send("work_claim", ClaimToWork(claim_id=claim["claim_id"], run=run))
        for claim in run["claims"]
    ]


def leave_in_progress(state: ClaimToWork, error: NodeError) -> None:
    """Leave a claim for the next dispatch to carry on, so this one goes on."""
    print(f"{state['claim_id']}: left in progress, after {error.error!r}", flush=True)


def build(
    claims: ClaimAgent, spent: list[OutOfCredit]
) -> CompiledStateGraph[Any, Any, Any, Any]:
    """Build the dispatcher around the claim agent.

    Once OpenRouter refuses a claim over spending it is noted in `spent`, and no other
    claim starts, since none could be worked.
    """

    def work_claim(state: ClaimToWork) -> None:
        """Run the claim agent on one claim, and again if it goes back to the queue."""
        try:
            while not spent and claims.run_claim(state["claim_id"], state["run"]):
                pass
        except OutOfCredit as refused:
            spent.append(refused)

    waits = RetryPolicy(
        max_attempts=TRIES,
        initial_interval=FIRST_WAIT,
        retry_on=(ModelRateLimitError, ModelTimeoutError, api.Busy),
    )
    builder = StateGraph(Dispatch)
    builder.add_node("list_claims", list_claims)
    builder.add_node(
        "work_claim",
        work_claim,
        input_schema=ClaimToWork,
        retry_policy=waits,
        # LangGraph passes the error, but its types leave that signature out.
        error_handler=cast(Any, leave_in_progress),
    )
    builder.add_edge(START, "list_claims")
    builder.add_conditional_edges("list_claims", fan_out, ["work_claim"])
    builder.add_edge("work_claim", END)
    return builder.compile()


def work_run(run: api.Json, claims: ClaimAgent) -> None:
    """Work every claim in a run, then record that the run finished."""
    config: RunnableConfig = {"max_concurrency": run["agents"]}
    spent: list[OutOfCredit] = []
    build(claims, spent).invoke({"run_id": run["run_id"]}, config)
    if spent:
        raise spent[0]
    api.finish_run(run)
