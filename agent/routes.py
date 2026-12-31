"""The two routes to the claim agent's tools: the Gateway, or straight to each layer."""

import os
from typing import Any, Protocol

from agent import api
from agent.direct import Direct
from agent.gateway import Gateway


class Route(Protocol):
    """A way to call the app and to name its operations on the claim's page."""

    def call_app(self, operation: str, arguments: api.Json) -> Any:
        """Call one of the app's operations and return its answer."""
        ...

    def app_name(self, operation: str) -> str:
        """Return an operation's name as this route knows it."""
        ...


def choose() -> Route:
    """Return the Gateway when UNDERCOVER_GATEWAY_URL is set, or the direct route."""
    url = os.getenv("UNDERCOVER_GATEWAY_URL")
    return Gateway(url) if url else Direct()
