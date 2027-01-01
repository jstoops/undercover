"""The agent, as the app reaches it: on the laptop, or on AgentCore Runtime."""

import json
import logging
import os
from functools import lru_cache
from typing import Any
from uuid import uuid4

import boto3
import httpx
from botocore import exceptions as aws
from botocore.config import Config
from fastapi import HTTPException

from backend.models import ClaimSet

DEFAULT_ADDRESS = "http://127.0.0.1:8080"
TIMEOUT = 10
# One attempt, since a second could start the same work twice, inside Lambda's 30
# seconds with time left for our own writes.
RUNTIME = Config(retries={"total_max_attempts": 1}, connect_timeout=5, read_timeout=20)
NEVER_CONNECTED = (
    httpx.ConnectError,
    httpx.ConnectTimeout,
    httpx.PoolTimeout,
    httpx.UnsupportedProtocol,
    aws.ConnectionError,
    aws.NoCredentialsError,
    aws.NoRegionError,
    aws.ParamValidationError,
)
ERROR_ANSWERS = (httpx.HTTPStatusError, aws.ClientError)

client = httpx.Client(timeout=TIMEOUT)
logger = logging.getLogger(__name__)


class NotTaken(HTTPException):
    """The agent didn't take the work, for certain, and why."""


class NotKnown(HTTPException):
    """The agent may have taken the work: it was asked, and no answer came back."""


@lru_cache
def runtime_client() -> Any:
    """Return the client for AgentCore Runtime, in the region the app runs in."""
    return boto3.client("bedrock-agentcore", config=RUNTIME)


def post(payload: dict[str, Any]) -> Any:
    """Send a payload to the agent at UNDERCOVER_AGENT, or on the laptop."""
    address = os.getenv("UNDERCOVER_AGENT") or DEFAULT_ADDRESS
    key = {"Authorization": f"Bearer {os.environ['UNDERCOVER_API_KEY']}"}
    answer = client.post(f"{address}/invocations", json=payload, headers=key)
    return answer.raise_for_status().json()


def invoke(runtime: str, payload: dict[str, Any]) -> Any:
    """Send a payload to the agent on Runtime, in a session of its own."""
    answer = runtime_client().invoke_agent_runtime(
        agentRuntimeArn=runtime,
        runtimeSessionId=f"undercover-{uuid4()}",
        payload=json.dumps(payload),
    )
    return json.loads(answer["response"].read())


def ask(operation: str, **inputs: Any) -> None:
    """Ask the agent to take some work. Raise NotTaken or NotKnown if it didn't."""
    payload = {"operation": operation, **inputs}
    runtime = os.getenv("UNDERCOVER_AGENT_RUNTIME")
    try:
        answer = invoke(runtime, payload) if runtime else post(payload)
        refused = None if answer.get("accepted") else answer["refused"]
    except NEVER_CONNECTED as error:
        logger.warning("The agent couldn't be reached: %r", error)
        raise NotTaken(503, "The agent isn't running") from error
    except ERROR_ANSWERS as error:
        logger.warning("The agent answered %s with an error: %r", operation, error)
        raise NotTaken(502, "The agent couldn't start the work") from error
    except Exception as error:  # Once it was sent, the work may have started.
        logger.warning("No answer came back from the agent: %r", error)
        raise NotKnown(
            504,
            "The agent didn't answer. Reload the page to see whether it went through",
        ) from error
    if refused:
        raise NotTaken(409, refused)


def start_dispatch(agents: int) -> None:
    """Ask the agent to start a dispatch."""
    ask("start_dispatch", agents=agents)


def start_evaluation(agents: int, claim_set: ClaimSet, tiny: bool) -> None:
    """Ask the agent to start an evaluation on one of the labelled sets."""
    ask("start_evaluation", agents=agents, claim_set=claim_set, tiny=tiny)


def start_round(handler_id: str) -> None:
    """Ask the agent to start a round of the improver for a handler."""
    ask("start_round", handler_id=handler_id)


def approve(round_id: int, proposal_id: int, handler_id: str) -> None:
    """Pass a handler's approval of a proposal to the agent."""
    given = {"proposal_id": proposal_id, "handler_id": handler_id}
    ask("approve", round_id=round_id, **given)


def reject(round_id: int, proposal_id: int, handler_id: str, reason: str) -> None:
    """Pass a handler's rejection of a proposal, with the reason, to the agent."""
    given = {"proposal_id": proposal_id, "handler_id": handler_id}
    ask("reject", round_id=round_id, **given, reason=reason)


def resume_claim(claim_id: str) -> None:
    """Ask the agent to carry on a claim that a handler has answered.

    The handler's answer stands whatever happens, so a failure is only logged.
    """
    try:
        ask("resume_claim", claim_id=claim_id)
    except HTTPException as error:
        logger.warning("The agent didn't resume %s: %s", claim_id, error.detail)
