"""The direct route: the app over HTTP with the agent's key."""

from typing import Any

from agent import api


class Direct:
    """Calls the app itself, where each operation has its own name."""

    def call_app(self, operation: str, arguments: api.Json) -> Any:
        """Call the function of agent/api.py that is named for the operation."""
        return getattr(api, operation)(**arguments)

    def app_name(self, operation: str) -> str:
        """Return an operation's name, which is its own."""
        return operation
