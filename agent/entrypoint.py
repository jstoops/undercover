"""The agent's AgentCore app: who may call it, reading a payload, and answering.

npm run dev serves it on the laptop, and runtime/main.py runs it on AgentCore Runtime.
Importing it opens nothing, because every session on Runtime starts from one snapshot.
"""

import hmac
import os
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import Any

from bedrock_agentcore import BedrockAgentCoreApp
from bedrock_agentcore.runtime.context import RequestContext
from pydantic import ValidationError
from starlette.exceptions import HTTPException

from agent import api, background, operations, startup


def read(payload: Any) -> operations.Asked:
    """Read a payload as the operation it names, or answer 400 with what's wrong."""
    try:
        return operations.PAYLOAD.validate_python(payload)
    except ValidationError as error:
        said = []
        for wrong in error.errors():
            field = ".".join(str(part) for part in wrong["loc"][1:])
            said.append(f"{field}: {wrong['msg']}" if field else wrong["msg"])
        raise HTTPException(400, "; ".join(said)) from error


def check_caller(payload: Any, headers: dict[str, str] | None) -> None:
    """Refuse a caller without our key. On Runtime, AWS has checked the caller."""
    asks_health = isinstance(payload, dict) and payload.get("operation") == "health"
    if asks_health or startup.on_runtime():
        return
    given = (headers or {}).get("Authorization", "")
    if not hmac.compare_digest(given.encode(), f"Bearer {api.key()}".encode()):
        raise HTTPException(401, "This needs the agent's key")


def leave_at_once(
    started: startup.Startup,
) -> Callable[[Any], AbstractAsyncContextManager[None]]:
    """Make the hook that ends the process when it is told to stop.

    Its claim agents would otherwise keep the process alive until every claim is
    worked. They save each step, so the next dispatch carries on from there.
    """

    @asynccontextmanager
    async def lifespan(app: BedrockAgentCoreApp) -> AsyncIterator[None]:
        yield
        if app.get_async_task_info()["active_count"]:
            os._exit(0)
        started.close()

    return lifespan


def create_app(open_agent: startup.OpenAgent | None = None) -> BedrockAgentCoreApp:
    """Build the app, around our claim agent unless it is given another."""
    started, desk = startup.Startup(open_agent), operations.Desk()
    app = BedrockAgentCoreApp(lifespan=leave_at_once(started))

    @app.entrypoint
    def answer(payload: Any, context: RequestContext) -> dict[str, Any]:
        """Take the operation a payload names, and work it after answering."""
        check_caller(payload, context.request_headers)
        asked = read(payload)
        claims = started.ready()
        if isinstance(asked, operations.Health):
            return {"healthy": True}
        try:
            work = desk.take(asked, claims)
        except api.Refused as refused:
            return {"refused": refused.detail}
        background.start(app, work)
        return {"accepted": True}

    return app


app = create_app()
