"""Servers for the agent's tests: a stand-in for the AgentCore Gateway."""

import json
import threading
import time
from collections.abc import Iterator
from contextlib import asynccontextmanager, contextmanager
from typing import Any

import uvicorn
from mcp.server.fastmcp.exceptions import ToolError
from mcp.server.lowlevel import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.shared.exceptions import McpError
from mcp.types import (
    CallToolRequest,
    CallToolResult,
    ErrorData,
    ListToolsRequest,
    ListToolsResult,
    ServerResult,
    TextContent,
    Tool,
)
from starlette.applications import Starlette
from starlette.routing import Mount

from agent import api
from context.server import build_server

LIMIT = 1000


@contextmanager
def serve(app) -> Iterator[str]:
    """Serve an app on a free port of its own, and give its address."""
    config = uvicorn.Config(app, port=0, log_level="error", lifespan="on")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.01)
    port = server.servers[0].sockets[0].getsockname()[1]
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join()


def answered(text, failed=False) -> CallToolResult:
    return CallToolResult(content=[TextContent(type="text", text=text)], isError=failed)


def denied(message) -> McpError:
    return McpError(ErrorData(code=-32002, message=message))


class StandInGateway:
    """Makes tools of the agent's API document and the context layer's own tools.

    Its Policy forbids payments over $1,000, and the tools named in `forbidden`. Each
    call is kept in `calls`, and each request's signature in `signatures`.
    """

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.signatures: list[str] = []
        self.forbidden: set[str] = set()
        self.wait = 0.0
        self.context = build_server(None)
        document = api.call("GET", "/agent/openapi.json")
        self.operations = {
            operation["operationId"]: (method, path, operation)
            for path, methods in document["paths"].items()
            for method, operation in methods.items()
        }

    def call_app(self, operation, arguments) -> CallToolResult:
        """Call the app as the Gateway does, wording a refusal as the Gateway does."""
        method, path, described = self.operations[operation]
        given = dict(arguments)
        places = {p["name"]: p["in"] for p in described.get("parameters", [])}
        query = {}
        for name, place in places.items():
            if place == "query":
                query[name] = given.pop(name)
            else:
                path = path.replace(f"{{{name}}}", str(given.pop(name)))
        response = api.client.request(
            method,
            f"{api.LAPTOP}{path}",
            params=query or None,
            json=given or None,
            headers={"X-API-Key": "the-agents-key-in-every-test-0123456789"},
        )
        if response.is_success:
            return answered(response.text)
        said = f"API request failed with status: {response.status_code}"
        return answered(f"Client error: {said} - {response.text}", failed=True)

    async def list_tools(self, _: ListToolsRequest) -> ServerResult:
        """List the tools, as the client asks after its first call of one."""
        named = [f"undercover-app___{operation}" for operation in self.operations]
        lookups = await self.context.list_tools()
        named += [f"undercover-context___{tool.name}" for tool in lookups]
        listed = [Tool(name=name, inputSchema={"type": "object"}) for name in named]
        return ServerResult(ListToolsResult(tools=listed))

    async def answer(self, request: CallToolRequest) -> ServerResult:
        """Answer one call, or refuse it as the Policy does."""
        name, arguments = request.params.name, request.params.arguments or {}
        self.calls.append((name, arguments))
        time.sleep(self.wait)
        target, tool = name.split("___")
        over = tool == "pay_claim" and arguments["amount"] > LIMIT
        if over or tool in self.forbidden:
            raise denied(f"Tool Execution Denied: {name} is not allowed by the policy")
        if target == "undercover-app":
            return ServerResult(self.call_app(tool, arguments))
        assert target == "undercover-context"
        try:
            blocks = await self.context.call_tool(tool, arguments)
        except ToolError as error:
            return ServerResult(answered(str(error), failed=True))
        return ServerResult(
            CallToolResult(content=[b for b in blocks if isinstance(b, TextContent)])
        )

    def app(self) -> Starlette:
        """Return the Gateway as a web app."""
        server = Server("gateway")
        server.request_handlers[CallToolRequest] = self.answer
        server.request_handlers[ListToolsRequest] = self.list_tools
        manager = StreamableHTTPSessionManager(
            server, json_response=True, stateless=True
        )

        async def handle(scope, receive, send):
            headers = dict(scope["headers"])
            self.signatures.append(headers.get(b"authorization", b"").decode())
            await manager.handle_request(scope, receive, send)

        @asynccontextmanager
        async def lifespan(_):
            async with manager.run():
                yield

        return Starlette(routes=[Mount("/mcp", app=handle)], lifespan=lifespan)


def read(message) -> Any:
    """Read a tool's answer from the message the model got."""
    return json.loads(message.text)
