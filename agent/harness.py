"""The UnderCover Agent's harness: the model, the claim agent and the queue agent.

The claim agent is a LangGraph graph that works one claim, saving its progress
after every step. The queue agent plans a run as a to-do list and hands each claim
to the claim agent. Their tools are in agent/tools.py, and every call to the
backend is in agent/api.py.
"""

import json
import os
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import Context
from dataclasses import dataclass
from typing import Annotated, Any, TypedDict, cast

import httpx
from langchain.agents import create_agent
from langchain.agents.middleware import (
    AgentMiddleware,
    AgentState,
    ModelRetryMiddleware,
    TodoListMiddleware,
    ToolCallRequest,
    hook_config,
)
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    AnyMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.runnables import RunnableConfig
from langchain_openai import ChatOpenAI
from langfuse.langchain import CallbackHandler
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.graph.state import CompiledStateGraph
from langgraph.prebuilt import ToolNode
from langgraph.prebuilt.tool_node import ToolInvocationError
from langgraph.runtime import Runtime, get_runtime
from langgraph.types import Command, RetryPolicy, interrupt
from psycopg import Connection
from psycopg.rows import DictRow, dict_row
from psycopg_pool import ConnectionPool
from pydantic import SecretStr

from agent import api, tools

SCHEMA = "undercover"
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_MODEL = "openai/gpt-6-luna"
DEFAULT_IGNORED_PROVIDERS = "wafer"
MODEL_TIMEOUT = 120
MODEL_RETRIES = 3
BACKEND_RETRIES = 2
RETRY_DELAY = 1.0
MODEL_CALL_LIMIT = 30
MAX_REMINDERS = 3
TODO_TOOL = (
    "Write your to-do list for this run. It replaces the whole list, so send every"
    " item each time, in order. Each item has its content, starting with its claim"
    " id, and a status: pending, in_progress or completed."
)

Graph = CompiledStateGraph[Any, Any, Any, Any]
Middleware = AgentMiddleware[Any, Any, Any]
ToolHandler = Callable[[ToolCallRequest], ToolMessage | Command[Any]]


def ignored_providers() -> list[str]:
    """Return the OpenRouter providers to skip: OPENROUTER_IGNORE, or Wafer."""
    names = os.getenv("OPENROUTER_IGNORE", DEFAULT_IGNORED_PROVIDERS).split(",")
    return [name.strip() for name in names if name.strip()]


def model() -> ChatOpenAI:
    """Return the model named in MODEL_NAME, or GPT-6 Luna by default."""
    name = os.getenv("MODEL_NAME")
    ignore = ignored_providers()
    return ChatOpenAI(
        model=name or DEFAULT_MODEL,
        base_url=OPENROUTER_BASE_URL,
        api_key=SecretStr(os.environ["OPENROUTER_API_KEY"]),
        reasoning_effort=None if name else "low",
        timeout=MODEL_TIMEOUT,
        extra_body={"provider": {"ignore": ignore}} if ignore else None,
    )


def tracing() -> list[BaseCallbackHandler]:
    """Return Langfuse's tracing, or none when its keys aren't set."""
    return [CallbackHandler()] if os.getenv("LANGFUSE_PUBLIC_KEY") else []


def model_retries() -> ModelRetryMiddleware:
    """Try a failed model call again, such as a provider error or a timeout."""
    return ModelRetryMiddleware(
        max_retries=MODEL_RETRIES, initial_delay=RETRY_DELAY, on_failure="error"
    )


def show_refusal(error: Exception) -> str:
    """Show the model a refusal or its own bad arguments; anything else is an error."""
    if isinstance(error, api.Refused):
        return json.dumps({"detail": error.detail})
    if isinstance(error, ToolInvocationError):
        return json.dumps({"detail": error.message})
    raise error


class ClaimState(TypedDict):
    """What the graph keeps for one claim."""

    messages: Annotated[list[AnyMessage], add_messages]
    claim_id: str
    status: str
    decision: str | None
    payout: float


@dataclass(frozen=True)
class Work:
    """The stretch of work a graph runs in, which isn't saved with its state."""

    work_id: int


def step(config: RunnableConfig, kind: str, name: str, content: str) -> api.Json:
    """Make one step on the thread being run."""
    return api.step(config.get("configurable", {})["thread_id"], kind, name, content)


def record(
    state: ClaimState, config: RunnableConfig, kind: str, name: str, content: str
) -> None:
    """Record one step on the claim being worked."""
    api.add_step(state["claim_id"], step(config, kind, name, content))


def record_reply(reply: AIMessage, config: RunnableConfig, work_id: int) -> None:
    """Record a model call: its tokens, its cost and the steps of its reply."""
    steps = [step(config, "reply", "", reply.text)] if reply.text else []
    for call in reply.tool_calls:
        args = json.dumps(call["args"])
        steps.append(step(config, "tool_call", call["name"], args))
    usage = reply.response_metadata["token_usage"]
    api.add_model_call(
        work_id,
        usage["prompt_tokens"],
        usage["completion_tokens"],
        usage["cost"],
        steps,
    )


def record_result(
    request: ToolCallRequest, handler: ToolHandler
) -> ToolMessage | Command[Any]:
    """Run a tool and record what it returned, refusals included."""
    result = handler(request)
    if isinstance(result, ToolMessage):
        state, config = cast(ClaimState, request.state), request.runtime.config
        record(state, config, "tool_result", result.name or "", result.text)
    return result


def check(state: ClaimState) -> dict[str, Any]:
    """Read where the claim stands from the backend, which has the last word."""
    claim = api.get_claim(state["claim_id"])
    decision = claim["decision"] or {"decision": None, "payout": 0.0}
    return {
        "status": claim["status"],
        "decision": decision["decision"],
        "payout": decision["payout"],
    }


def approval(state: ClaimState) -> None:
    """Wait for a handler to sign off a payout, unless the backend says one has."""
    if api.get_claim(state["claim_id"])["status"] == "awaiting_sign_off":
        interrupt({"claim_id": state["claim_id"], "payout": state["payout"]})


def pay(state: ClaimState, config: RunnableConfig) -> None:
    """Pay the claim; the backend pays it once, however often this runs."""
    amount = state["payout"]
    record(state, config, "tool_call", "pay_claim", json.dumps({"amount": amount}))
    payment = api.pay_claim(state["claim_id"], amount)["payment"]
    record(state, config, "tool_result", "pay_claim", json.dumps(payment))


def last_calls(state: ClaimState) -> list[str]:
    """Return the names of the tools the model last asked for."""
    replies = [m for m in state["messages"] if isinstance(m, AIMessage)]
    return [call["name"] for call in replies[-1].tool_calls]


def after_agent(state: ClaimState) -> str:
    """Run the tools the model asked for, or stop when it asked for none."""
    return "tools" if last_calls(state) else END


def after_tools(state: ClaimState) -> str:
    """Check the claim after a decision, or go back to the model."""
    return "check" if "decide_claim" in last_calls(state) else "agent"


def after_check(state: ClaimState) -> str:
    """Pay an approval, after a handler's sign-off if the backend wants one."""
    if state["decision"] is None:
        return "agent"
    if state["status"] == "awaiting_sign_off":
        return "approval"
    return "pay" if state["decision"] == "approve" else END


def claim_graph(model: BaseChatModel, checkpointer: BaseCheckpointSaver[Any]) -> Graph:
    """Build the claim agent's graph, which saves its state to the checkpointer."""
    model_with_tools = model.bind_tools(tools.CLAIM_TOOLS).with_retry(
        stop_after_attempt=MODEL_RETRIES + 1,
        exponential_jitter_params={"initial": RETRY_DELAY, "jitter": RETRY_DELAY},
    )

    def agent(state: ClaimState, config: RunnableConfig) -> dict[str, Any]:
        """Call the model with the conversation so far, and record its reply."""
        calls = sum(isinstance(message, AIMessage) for message in state["messages"])
        if calls >= MODEL_CALL_LIMIT:
            raise RuntimeError(f"The agent reached its limit of {calls} model calls")
        reply = model_with_tools.invoke(state["messages"])
        record_reply(reply, config, get_runtime(Work).context.work_id)
        return {"messages": [reply]}

    run_tools = ToolNode(
        tools.CLAIM_TOOLS,
        handle_tool_errors=show_refusal,
        wrap_tool_call=record_result,
    )
    builder = StateGraph(ClaimState, context_schema=Work)
    builder.set_node_defaults(
        retry_policy=RetryPolicy(
            max_attempts=BACKEND_RETRIES + 1,
            initial_interval=RETRY_DELAY,
            retry_on=httpx.TransportError,
        )
    )
    builder.add_node("agent", agent)
    builder.add_node("tools", run_tools)
    builder.add_node("check", check)
    builder.add_node("approval", approval)
    builder.add_node("pay", pay)
    builder.add_edge(START, "agent")
    builder.add_conditional_edges("agent", after_agent, ["tools", END])
    builder.add_conditional_edges("tools", after_tools, ["check", "agent"])
    builder.add_conditional_edges(
        "check", after_check, ["agent", "approval", "pay", END]
    )
    builder.add_edge("approval", "pay")
    builder.add_edge("pay", END)
    return builder.compile(checkpointer=checkpointer)


@contextmanager
def checkpointer() -> Iterator[PostgresSaver]:
    """Open the checkpointer on Supabase, with its tables in our own schema."""
    with ConnectionPool(
        os.environ["DATABASE_URL"],
        min_size=1,
        max_size=1,
        check=ConnectionPool.check_connection,
        kwargs={
            "autocommit": True,
            "prepare_threshold": 0,
            "row_factory": dict_row,
            "options": f"-c search_path={SCHEMA}",
        },
    ) as pool:
        with pool.connection() as connection:
            connection.execute(f"CREATE SCHEMA IF NOT EXISTS {SCHEMA}")
        saver = PostgresSaver(cast(ConnectionPool[Connection[DictRow]], pool))
        saver.setup()
        yield saver


class ShowProgress(AgentMiddleware[AgentState[Any], tools.RunContext, Any]):
    """Show how a run is going: its to-do list on the dashboard, each claim's report."""

    def wrap_tool_call(
        self, request: ToolCallRequest, handler: ToolHandler
    ) -> ToolMessage | Command[Any]:
        """Save each new to-do list, and print each claim's one-line report."""
        result = handler(request)
        call = request.tool_call
        if call["name"] == "write_todos" and isinstance(result, Command):
            run = cast(tools.RunContext, request.runtime.context)
            api.save_todos(run.run_id, call["args"]["todos"])
        if call["name"] == "work_claim" and isinstance(result, ToolMessage):
            print(result.text, flush=True)
        return result


class MissedClaimsCheck(AgentMiddleware[AgentState[Any], tools.RunContext, Any]):
    """Before the queue agent finishes, send it back to claims within its cap."""

    @hook_config(can_jump_to=["model"])
    def after_model(
        self, state: AgentState[Any], runtime: Runtime[tools.RunContext]
    ) -> dict[str, Any] | None:
        """When the agent replies without a tool call, look for claims it missed."""
        last = state["messages"][-1]
        run = runtime.context
        if not isinstance(last, AIMessage) or last.tool_calls:
            return None
        if run.reminders >= MAX_REMINDERS:
            return None
        missed = run.within_reach([claim["claim_id"] for claim in api.waiting_claims()])
        if not missed:
            return None
        run.reminders += 1
        reminder = (
            f"Before you finish: {', '.join(missed)} still waiting within your cap of"
            f" {run.cap} claims. Work them with work_claim, then write your summary."
        )
        return {"messages": [HumanMessage(content=reminder)], "jump_to": "model"}


def queue_agent(model: BaseChatModel) -> Graph:
    """Build the queue agent, which plans a run and hands out each claim."""
    middleware: list[Middleware] = [
        TodoListMiddleware(system_prompt="", tool_description=TODO_TOOL),
        ShowProgress(),
        model_retries(),
        MissedClaimsCheck(),
    ]
    return create_agent(
        model,
        tools=tools.QUEUE_TOOLS,
        system_prompt=api.get_instructions()["queue"],
        middleware=middleware,
        context_schema=tools.RunContext,
    )


def outcome(claim: api.Json) -> str:
    """Say in one line how a claim was decided, from its record."""
    decision = claim["decision"]
    if decision["decision"] != "approve":
        return f"{claim['claim_id']}: {decision['decision']}"
    if claim["payment"]:
        state = "paid"
    elif claim["status"] == "awaiting_sign_off":
        state = "waiting for sign-off"
    else:
        state = "not paid yet"
    return f"{claim['claim_id']}: approve ${decision['payout']:,.2f}, {state}"


def failure(claim: api.Json, reason: str) -> str:
    """Say in one line that a claim failed, and where it went."""
    if claim["status"] == "left_for_handler":
        return f"{claim['claim_id']}: failed again ({reason}), left for a handler"
    return f"{claim['claim_id']}: failed ({reason}), back in the queue for another try"


@dataclass(frozen=True)
class ClaimAgent:
    """The claim agent: its graph, and what watches it, such as Langfuse."""

    graph: Graph
    callbacks: list[BaseCallbackHandler]

    def start(self, claim_id: str) -> str:
        """Work a waiting claim from a clean start, on a thread of its own."""
        try:
            claim = api.start_claim(claim_id, thread_id=str(uuid.uuid4()))
        except api.Refused as refused:
            return f"{refused.detail}, so there is nothing to do"
        return self.work(claim)

    def carry_on(self, claim_id: str) -> str:
        """Work a claim in progress from where it was stopped."""
        return self.work(api.get_claim(claim_id))

    def work(self, claim: api.Json) -> str:
        """Run a claim's thread as far as it goes, and report in one line."""
        claim_id, thread_id = claim["claim_id"], claim["thread_id"]
        config: RunnableConfig = {
            "configurable": {"thread_id": thread_id},
            "callbacks": self.callbacks,
            "metadata": {"langfuse_session_id": f"{claim_id}-{thread_id}"},
        }
        error = None
        work_id = api.start_work(claim_id)
        try:
            # A clean context: under the queue agent this would run as a child of its
            # tool call, and Langfuse gives a session only to a top-level run.
            Context().run(
                self.graph.invoke,
                self.next_input(claim, config),
                config,
                context=Work(work_id),
                durability="sync",
            )
        except Exception as raised:  # One bad claim must never stop the run.
            error = f"{type(raised).__name__}: {raised}"[:300]
        finally:
            api.finish_work(work_id)
        claim = api.get_claim(claim_id)
        if claim["decision"]:
            return outcome(claim) + (f", after an error: {error}" if error else "")
        reason = error or "the agent finished without recording a decision"
        return failure(api.fail_claim(claim_id, thread_id, reason), reason)

    def next_input(
        self, claim: api.Json, config: RunnableConfig
    ) -> ClaimState | Command[Any] | None:
        """Choose what the thread needs next: a start, the sign-off, or to carry on."""
        saved = self.graph.get_state(config)
        if saved.created_at is None:
            instructions = SystemMessage(api.get_instructions()["claim"])
            request = HumanMessage(f"Please decide {claim['claim_id']}.")
            return {
                "messages": [instructions, request],
                "claim_id": claim["claim_id"],
                "status": claim["status"],
                "decision": None,
                "payout": 0.0,
            }
        return Command(resume=claim["sign_off"]) if saved.interrupts else None


@contextmanager
def open_claim_agent(model: BaseChatModel) -> Iterator[ClaimAgent]:
    """Open the claim agent on Supabase and Langfuse, for either entry point."""
    with checkpointer() as saver:
        yield ClaimAgent(claim_graph(model, saver), tracing())


def work_claim(claim_id: str, claims: ClaimAgent) -> str:
    """Work one named claim, carrying on with it if it was stopped partway."""
    if claim_id in [claim["claim_id"] for claim in api.claims_in_progress()]:
        return claims.carry_on(claim_id)
    return claims.start(claim_id)


def pay_decided(claims: ClaimAgent) -> list[str]:
    """Pay the claims approved or signed off while the agent was away."""
    return [claims.carry_on(claim["claim_id"]) for claim in api.unpaid_claims()]


def run_queue(cap: int, model: BaseChatModel, claims: ClaimAgent) -> str:
    """Work the queue up to the cap, stopped claims first, and return the summary."""
    queue = queue_agent(model)
    run = tools.RunContext(api.start_run(cap), cap, claims.start)
    request = f"Please work the queue. Your cap for this run is {cap} claims."
    try:
        reports = []
        for claim in api.stopped_claims():
            run.started.add(claim["claim_id"])
            reports.append(claims.carry_on(claim["claim_id"]))
            print(reports[-1], flush=True)
        if reports:
            request += (
                " These claims were stopped partway through the last run. They have"
                " now been carried on and count towards your cap, so include them in"
                " your summary:\n" + "\n".join(reports)
            )
        state = queue.invoke(
            {"messages": [{"role": "user", "content": request}]}, context=run
        )
    except Exception as error:
        api.finish_run(run.run_id, "stopped", f"The run stopped: {error!r}")
        raise
    summary = state["messages"][-1].text
    api.finish_run(run.run_id, "finished", summary)
    return summary
