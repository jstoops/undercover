"""Recording what the agent does on a claim, as steps on the claim's page."""

import json
from collections.abc import Callable
from typing import Any, cast

from langchain.agents.middleware import ToolCallRequest
from langchain_core.messages import AIMessage, ToolCall, ToolMessage
from langchain_core.runnables import RunnableConfig
from langgraph.runtime import get_runtime
from langgraph.types import Command

from agent import api, tools
from agent.state import ClaimState, Work

ToolHandler = Callable[[ToolCallRequest], ToolMessage | Command[Any]]


def step(config: RunnableConfig, kind: str, name: str, content: str) -> api.Json:
    """Make one step on the thread being run."""
    return api.step(config.get("configurable", {})["thread_id"], kind, name, content)


def record(
    state: ClaimState, config: RunnableConfig, kind: str, name: str, content: str
) -> None:
    """Record one step on the claim being worked."""
    api.add_step(state["claim_id"], step(config, kind, name, content))


def record_usage(usage: api.Json, steps: list[api.Json]) -> None:
    """Record a model call in this stretch of work: its tokens, cost and steps."""
    api.add_model_call(
        get_runtime(Work).context.work_id,
        usage["prompt_tokens"],
        usage["completion_tokens"],
        usage["cost"],
        steps,
    )


def record_reply(reply: AIMessage, config: RunnableConfig) -> None:
    """Record one of the claim agent's model calls, with the steps of its reply."""
    route = get_runtime(Work).context.route
    steps = [step(config, "reply", "", reply.text)] if reply.text else []
    for call in reply.tool_calls:
        name = tools.shown_name(call["name"], route)
        steps.append(step(config, "tool_call", name, json.dumps(call["args"])))
    record_usage(reply.response_metadata["token_usage"], steps)


def result_step(asked: ToolCall, result: ToolMessage) -> tuple[str, str]:
    """Return the kind of step a tool's result makes, and what the step holds."""
    if result.status == "error":
        return "refusal", result.text
    searched = asked["name"] == tools.search_memory.name
    if not searched and asked["name"] not in tools.LOOKUPS:
        return "tool_result", result.text
    found = {"asked": asked["args"], "found": json.loads(result.text)}
    return "memory_search" if searched else "lookup", tools.as_text(found)


def record_result(
    request: ToolCallRequest, handler: ToolHandler
) -> ToolMessage | Command[Any]:
    """Run a tool and record what it returned, or the refusal it met."""
    result = handler(request)
    if isinstance(result, ToolMessage):
        state, runtime = cast(ClaimState, request.state), request.runtime
        route = cast(Work, runtime.context).route
        name = tools.shown_name(request.tool_call["name"], route)
        kind, content = result_step(request.tool_call, result)
        record(state, runtime.config, kind, name, content)
    return result
