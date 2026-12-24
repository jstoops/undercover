"""The agent's service: the backend's calls to it, to start runs and pay claims."""

import logging
import os
from typing import Any

import httpx
from fastapi import HTTPException

DEFAULT_ADDRESS = "http://127.0.0.1:8002"
TIMEOUT = 5

client = httpx.Client(timeout=TIMEOUT)
logger = logging.getLogger(__name__)


def post(path: str, body: dict[str, Any] | None = None) -> httpx.Response:
    """Send the service a request, at UNDERCOVER_AGENT or its usual address."""
    address = os.getenv("UNDERCOVER_AGENT", DEFAULT_ADDRESS)
    return client.post(f"{address}{path}", json=body)


def resume_claim(claim_id: str) -> None:
    """Ask the agent to pick a claim back up; the next dispatch does if this can't."""
    try:
        post(f"/claims/{claim_id}/resume").raise_for_status()
    except httpx.HTTPError as error:
        logger.warning("The next dispatch will pay %s: %r", claim_id, error)


def start_run(path: str, body: dict[str, Any]) -> None:
    """Ask the service to start a run, and pass on its refusal or its absence."""
    try:
        answer = post(path, body)
    except httpx.TransportError as error:
        raise HTTPException(503, "The agent's service isn't running") from error
    if answer.status_code == httpx.codes.CONFLICT:
        raise HTTPException(409, answer.json()["detail"])
    answer.raise_for_status()


def start_dispatch(agents: int) -> None:
    """Ask the service to start a dispatch."""
    start_run("/dispatches", {"agents": agents})
