"""Getting the agent ready, once in its process, on the first request."""

import os
import random
import re
from collections.abc import Callable
from contextlib import AbstractContextManager, ExitStack
from threading import Lock
from typing import Any

from bedrock_agentcore.identity.auth import requires_api_key

from agent import harness
from agent.background import stop_everything

# The deployment names each credential's provider in Identity, in a setting like this.
PROVIDER = re.compile(r"AGENTCORE_CREDENTIAL_(\w+)_NAME")
RESTARTED = "The agent was restarted"

OpenAgent = Callable[[], AbstractContextManager[harness.ClaimAgent]]


def providers() -> dict[str, str]:
    """Return each credential's provider in Identity, by the setting it is for."""
    named = ((PROVIDER.fullmatch(name), value) for name, value in os.environ.items())
    return {match[1]: value for match, value in named if match}


def on_runtime() -> bool:
    """Say whether this is AgentCore Runtime, rather than a host of its own."""
    return bool(providers())


def fetch(provider: str) -> str:
    """Fetch a credential from Identity, with the token of the request in hand."""
    given: Any = requires_api_key(provider_name=provider)(lambda api_key: api_key)
    return given()


def settle_in() -> None:
    """Make this session its own, and put each credential where .env puts it."""
    random.seed()  # Every session starts from one snapshot, with the same numbers.
    # boto3 signs for the region in the second of these, and Runtime may set the first.
    if region := os.getenv("AWS_REGION"):
        os.environ.setdefault("AWS_DEFAULT_REGION", region)
    os.environ.update({name: fetch(named) for name, named in providers().items()})


class Startup:
    """Gets the agent ready on the first request, and keeps it for the others."""

    def __init__(self, open_agent: OpenAgent | None) -> None:
        self.open_agent = open_agent or harness.open_claim_agent
        self.getting_ready = Lock()
        self.claims: harness.ClaimAgent | None = None
        self.opened = ExitStack()

    def ready(self) -> harness.ClaimAgent:
        """Return the claim agent, ready to work. A failure keeps nothing."""
        with self.getting_ready:
            if self.claims is None:
                if on_runtime():
                    settle_in()
                with ExitStack() as opening:
                    claims = opening.enter_context(self.open_agent())
                    stop_everything(RESTARTED)
                    self.opened = opening.pop_all()
                self.claims = claims
            return self.claims

    def close(self) -> None:
        """Let go of what getting ready opened."""
        self.opened.close()
