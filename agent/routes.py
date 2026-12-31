"""The two routes to the claim agent's tools: the Gateway, or straight to each layer."""

import os
from typing import Any, Protocol

from agent import api
from agent.direct import Direct
from agent.gateway import Gateway

LAPTOP = "http://127.0.0.1:8006/mcp"


class Route(Protocol):
    """A way to call the app and the context layer, and to name what they offer."""

    def call_app(self, operation: str, arguments: api.Json) -> Any:
        """Call one of the app's operations and return its answer."""
        ...

    def call_context(self, tool: str, arguments: api.Json) -> api.Json:
        """Call one of the context layer's tools and return its answer."""
        ...

    def app_name(self, operation: str) -> str:
        """Return an operation's name as this route knows it."""
        ...

    def context_name(self, tool: str) -> str:
        """Return a context layer tool's name as this route knows it."""
        ...


def choose() -> Route:
    """Return the Gateway when UNDERCOVER_GATEWAY_URL is set, or the direct route."""
    url = os.getenv("UNDERCOVER_GATEWAY_URL")
    return Gateway(url) if url else Direct(os.getenv("UNDERCOVER_CONTEXT") or LAPTOP)
