"""The improver's calls to the backend: its round, the results and its proposals.

They are apart from the claim agent's calls, which have no way to a score.
"""

from typing import Any

from agent import api


def call(
    round_id: int, part: str, body: api.Json | None = None, method: str = "POST"
) -> Any:
    """Call one of a round's operations."""
    return api.call(method, f"/rounds/{round_id}/{part}", body)


def start_round(handler_id: str) -> int:
    """Start a round for a handler, and return its id."""
    return api.call("POST", "/rounds", {"handler_id": handler_id})["round_id"]


def get_brief(round_id: int) -> api.Json:
    """What the improver needs for a round, and whether it may go on."""
    return call(round_id, "brief", method="GET")


def read_results(round_id: int) -> api.Json:
    """How the current version does, its mistakes, and what the round works to."""
    return call(round_id, "results", method="GET")


def add_call(round_id: int, tokens_in: int, tokens_out: int, cost: float) -> None:
    """Record one of the improver's model calls."""
    used = {"tokens_in": tokens_in, "tokens_out": tokens_out, "cost": cost}
    call(round_id, "calls", used)


def add_proposal(round_id: int, proposal: api.Json) -> None:
    """Record a proposal, to wait for a handler."""
    call(round_id, "proposals", proposal)


def decide_proposal(round_id: int, decision: api.Json) -> None:
    """Record a handler's approval or rejection of a proposal."""
    call(round_id, "decision", decision)


def start_evaluation(round_id: int) -> api.Json | None:
    """Start the next evaluation the round needs, or none when it can run no more."""
    return call(round_id, "evaluations")


def settle(round_id: int) -> api.Json:
    """Have the backend keep the new version or roll it back, and say why."""
    return call(round_id, "verdict")


def finish_round(round_id: int) -> None:
    """Record that the improver has nothing more to do in a round."""
    call(round_id, "finish")


def stop_rounds(why: str) -> None:
    """Stop a round whose work broke off, unless it waits for a handler."""
    api.call("POST", "/rounds/stop", {"why": why})
