"""The agent's service: the backend's one call to it, after a sign-off."""

import logging
import os

import httpx

DEFAULT_ADDRESS = "http://127.0.0.1:8002"
TIMEOUT = 5

client = httpx.Client(timeout=TIMEOUT)
logger = logging.getLogger(__name__)


def resume_claim(claim_id: str) -> None:
    """Ask the agent to pick a claim back up; its next run does if this can't."""
    address = os.getenv("UNDERCOVER_AGENT", DEFAULT_ADDRESS)
    try:
        client.post(f"{address}/claims/{claim_id}/resume").raise_for_status()
    except httpx.HTTPError as error:
        logger.warning("The agent will pay %s on its next run: %r", claim_id, error)
