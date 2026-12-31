"""Calling one tool on an MCP server, from the synchronous agent."""

import json
from dataclasses import dataclass

import httpx
from anyio.from_thread import BlockingPortalProvider
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_mcp_adapters.sessions import StreamableHttpConnection
from mcp.shared.exceptions import McpError
from mcp.types import CallToolResult, TextContent

from agent import api

SERVER = "server"
# One event loop, on a thread of its own, for every claim agent. It leaves the main
# thread's loop alone, which asyncio.run would take away.
portals = BlockingPortalProvider()


@dataclass(frozen=True)
class Answer:
    """A tool's answer, or why it failed."""

    text: str
    failed: bool


def first_cause(error: BaseException) -> BaseException:
    """Return the error inside the groups that the MCP client wraps it in."""
    while isinstance(error, BaseExceptionGroup):
        error = error.exceptions[0]
    return error


def call_tool(url: str, name: str, arguments: api.Json, auth: httpx.Auth) -> Answer:
    """Call a tool in a session of its own, signing its requests as auth says.

    A server that answers with an error of the protocol raises McpError, and one that
    can't be reached raises httpx's own error.
    """
    connection = StreamableHttpConnection(
        transport="streamable_http",
        url=url,
        timeout=api.TIMEOUT,
        sse_read_timeout=api.TIMEOUT,
        auth=auth,
    )

    async def ask() -> CallToolResult | McpError:
        async with MultiServerMCPClient({SERVER: connection}).session(SERVER) as opened:
            try:
                return await opened.call_tool(name, arguments)
            except McpError as error:
                return error

    try:
        with portals as portal:
            result = portal.call(ask)
    except BaseExceptionGroup as group:
        raise first_cause(group) from group
    if isinstance(result, McpError):
        raise result
    blocks = [block.text for block in result.content if isinstance(block, TextContent)]
    return Answer(text="".join(blocks), failed=result.isError)


def context_answer(answer: Answer, tool: str) -> api.Json:
    """Read the context layer's answer, or raise its refusal, on either route."""
    if answer.failed:
        # The server's framework puts this before the reason.
        prefix = f"Error executing tool {tool}: "
        raise api.ContextRefused(answer.text.removeprefix(prefix))
    return json.loads(answer.text)
