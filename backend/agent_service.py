"""The agent's service: the backend's calls to it, to start work."""

import logging
import os
from typing import Any

import httpx
from fastapi import HTTPException

from backend.models import ClaimSet

DEFAULT_ADDRESS = "http://127.0.0.1:8002"
TIMEOUT = 15

client = httpx.Client(timeout=TIMEOUT)
logger = logging.getLogger(__name__)


def post(path: str, body: dict[str, Any]) -> httpx.Response:
    """Send the service a request, at UNDERCOVER_AGENT or its usual address."""
    address = os.getenv("UNDERCOVER_AGENT", DEFAULT_ADDRESS)
    return client.post(f"{address}{path}", json=body)


def ask(path: str, body: dict[str, Any]) -> None:
    """Ask the service to start some work, and pass on its refusal or its absence."""
    try:
        answer = post(path, body)
    except httpx.TransportError as error:
        raise HTTPException(503, "The agent's service isn't running") from error
    if answer.status_code == httpx.codes.CONFLICT:
        raise HTTPException(409, answer.json()["detail"])
    answer.raise_for_status()


def start_dispatch(agents: int) -> None:
    """Ask the service to start a dispatch."""
    ask("/dispatches", {"agents": agents})


def start_evaluation(agents: int, claim_set: ClaimSet, tiny: bool) -> None:
    """Ask the service to start an evaluation on one of the labelled sets."""
    chosen = {"claim_set": claim_set, "tiny": tiny}
    ask("/evaluations", {"agents": agents, **chosen})


def start_round(handler_id: str) -> None:
    """Ask the service to start a round of the improver for a handler."""
    ask("/rounds", {"handler_id": handler_id})


def approve(round_id: int, proposal_id: int, handler_id: str) -> None:
    """Pass a handler's approval of a proposal to the service."""
    given = {"proposal_id": proposal_id, "handler_id": handler_id}
    ask(f"/rounds/{round_id}/approval", given)


def reject(round_id: int, proposal_id: int, handler_id: str, reason: str) -> None:
    """Pass a handler's rejection of a proposal, with the reason, to the service."""
    given = {"proposal_id": proposal_id, "handler_id": handler_id}
    ask(f"/rounds/{round_id}/rejection", given | {"reason": reason})


def resume_claim(claim_id: str) -> None:
    """Ask the service to carry on a claim that a handler has answered.

    The handler's answer stands whatever happens, so a failure is only logged.
    """
    try:
        ask(f"/claims/{claim_id}/resume", {})
    except HTTPException as error:
        logger.warning("The agent didn't resume %s: %s", claim_id, error.detail)
    except httpx.HTTPError as error:
        logger.warning("The agent didn't resume %s: %r", claim_id, error)
