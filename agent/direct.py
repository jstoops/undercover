"""The direct route: the app over HTTP with the agent's key, and the context layer."""

from typing import Any

import httpx

from agent import api, mcp_calls


class Direct:
    """Calls each layer itself, where every tool has its own name."""

    def __init__(self, context_url: str) -> None:
        self.context_url = context_url

    def call_app(self, operation: str, arguments: api.Json) -> Any:
        """Call the function of agent/api.py that is named for the operation."""
        return getattr(api, operation)(**arguments)

    def call_context(self, tool: str, arguments: api.Json) -> api.Json:
        """Call one of the context layer's tools, which needs no signature here."""
        unsigned = httpx.Auth()
        answer = mcp_calls.call_tool(self.context_url, tool, arguments, unsigned)
        return mcp_calls.context_answer(answer, tool)

    def app_name(self, operation: str) -> str:
        """Return an operation's name, which is its own."""
        return operation

    def context_name(self, tool: str) -> str:
        """Return a tool's name, which is its own."""
        return tool
