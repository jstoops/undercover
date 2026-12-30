"""The UnderCover Agent's harness: its model, its graph, and running it on a claim.

The claim agent is a LangGraph graph that works one claim, saving its progress
after every step. Its tools are in agent/tools.py, and every call to the backend is
in agent/api.py.
"""

import json
import os
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import Context
from dataclasses import dataclass, field
from functools import partial
from threading import Lock
from typing import Annotated, Any, TypedDict, cast

import httpx
from langchain.agents.middleware import ToolCallRequest
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.exceptions import (
    ModelAPIError,
    ModelConnectionError,
    ModelRateLimitError,
    ModelTimeoutError,
)
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    AnyMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.runnables import Runnable, RunnableConfig
from langchain_openai import ChatOpenAI
from langfuse.langchain import CallbackHandler
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode
from langgraph.prebuilt.tool_node import ToolInvocationError
from langgraph.runtime import get_runtime
from langgraph.types import Command, RetryPolicy, interrupt
from openai import APIStatusError
from psycopg import Connection
from psycopg.rows import DictRow, dict_row
from psycopg_pool import ConnectionPool
from pydantic import SecretStr

from agent import api, screening, tools

SCHEMA = "undercover"
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_EFFORT = "default"
DEFAULT_IGNORED_PROVIDERS = "wafer"
MODEL_TIMEOUT = 120
MODEL_RETRIES = 3
BACKEND_RETRIES = 2
RETRY_DELAY = 1.0
MODEL_CALL_LIMIT = 30
SECURITY_CHECK = "Security check"  # The section on a decision that the check made.
MAX_CONNECTIONS = 4
# Letting go of idle connections avoids a dead one without a check on every use.
IDLE_SECONDS = 60
# OpenRouter can also answer with an error in place of a reply, which ChatOpenAI
# raises as a ValueError. The dispatcher waits out rate limits and timeouts.
PASSING_ERRORS = (ModelAPIError, ModelConnectionError, ValueError)
# OpenRouter refuses a call with one of these once a limit on our key or account is
# spent. The other cause of a 402 is too many calls at once, which passes.
PAYMENT_REQUIRED, FORBIDDEN = 402, 403
TOO_MANY_AT_ONCE = "openrouter_in_flight_budget"

ClaimGraph = StateGraph[Any, Any, Any, Any]
Saver = BaseCheckpointSaver[Any]
Connections = ConnectionPool[Connection[DictRow]]
NewModel = Callable[[str, str], BaseChatModel]
ToolHandler = Callable[[ToolCallRequest], ToolMessage | Command[Any]]


class OutOfCredit(Exception):
    """OpenRouter refused a call because a spending limit is used up."""


def limit_source(error: APIStatusError) -> str | None:
    """Return which of OpenRouter's limits refused a call, or None for another cause."""
    body = error.body if isinstance(error.body, dict) else {}
    source = (body.get("metadata") or {}).get("limit_source")
    unnamed = "openrouter_credits" if error.status_code == PAYMENT_REQUIRED else None
    return source or unnamed


@contextmanager
def spending_refusals() -> Iterator[None]:
    """Turn a refusal over spending into a wait, or into OutOfCredit to stop the work.

    Trying again can't help until someone raises the limit or it resets.
    """
    try:
        yield
    except APIStatusError as error:
        source = limit_source(error)
        if error.status_code not in (PAYMENT_REQUIRED, FORBIDDEN) or source is None:
            raise
        if source == TOO_MANY_AT_ONCE:
            raise ModelRateLimitError(str(error)) from error
        raise OutOfCredit(
            "OpenRouter refused the agent's call, because our spending limit there"
            f" is used up ({source.removeprefix('openrouter_').replace('_', ' ')})"
        ) from error


def may_pass(error: Exception) -> bool:
    """Say whether a failed model call is worth another try."""
    waits = (ModelRateLimitError, ModelTimeoutError)
    return isinstance(error, PASSING_ERRORS + waits)


def ignored_providers() -> list[str]:
    """Return the OpenRouter providers to skip: OPENROUTER_IGNORE, or Wafer."""
    names = os.getenv("OPENROUTER_IGNORE", DEFAULT_IGNORED_PROVIDERS).split(",")
    return [name.strip() for name in names if name.strip()]


def make_model(name: str, effort: str) -> ChatOpenAI:
    """Return a model on OpenRouter at a reasoning effort, or at its own default."""
    ignore = ignored_providers()
    return ChatOpenAI(
        model=name,
        base_url=OPENROUTER_BASE_URL,
        api_key=SecretStr(os.environ["OPENROUTER_API_KEY"]),
        reasoning_effort=None if effort == DEFAULT_EFFORT else effort,
        timeout=MODEL_TIMEOUT,
        extra_body={"provider": {"ignore": ignore}} if ignore else None,
    )


def tracing() -> list[BaseCallbackHandler]:
    """Return Langfuse's tracing, or none when its keys aren't set."""
    return [CallbackHandler()] if os.getenv("LANGFUSE_PUBLIC_KEY") else []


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
    instructions_found: str | None  # The security check's reason, when it found any.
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


def record_call(usage: api.Json, steps: list[api.Json]) -> None:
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
    steps = [step(config, "reply", "", reply.text)] if reply.text else []
    for call in reply.tool_calls:
        args = json.dumps(call["args"])
        steps.append(step(config, "tool_call", call["name"], args))
    record_call(reply.response_metadata["token_usage"], steps)


def record_result(
    request: ToolCallRequest, handler: ToolHandler
) -> ToolMessage | Command[Any]:
    """Run a tool and record what it returned, refusals included."""
    result = handler(request)
    if isinstance(result, ToolMessage):
        state, config = cast(ClaimState, request.state), request.runtime.config
        record(state, config, "tool_result", result.name or "", result.text)
    return result


def after_screen(state: ClaimState) -> str:
    """Refer a claim with an instruction in it, or have the claim agent work it."""
    return "refer" if state["instructions_found"] else "agent"


def refer(state: ClaimState, config: RunnableConfig) -> None:
    """Refer a claim to a handler for the security check's reason."""
    decision: api.Json = {
        "decision": "refer",
        "payout": 0.0,
        "reason": state["instructions_found"],
        "section": SECURITY_CHECK,
    }
    record(state, config, "tool_call", "record_decision", json.dumps(decision))
    decided = tools.as_shown(api.record_decision(state["claim_id"], **decision))
    record(state, config, "tool_result", "record_decision", tools.as_text(decided))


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
    return "check" if "record_decision" in last_calls(state) else "agent"


def after_check(state: ClaimState) -> str:
    """Pay an approval, after a handler's sign-off if the backend wants one."""
    if state["decision"] is None:
        return "agent"
    if state["status"] == "awaiting_sign_off":
        return "approval"
    return "pay" if state["decision"] == "approve" else END


def with_retries(model: Runnable[Any, Any]) -> Runnable[Any, Any]:
    """Have a model try again after an error that may pass."""
    return model.with_retry(
        retry_if_exception_type=PASSING_ERRORS,
        stop_after_attempt=MODEL_RETRIES + 1,
        exponential_jitter_params={"initial": RETRY_DELAY, "jitter": RETRY_DELAY},
    )


def claim_graph(model: BaseChatModel, new_model: NewModel) -> ClaimGraph:
    """Build the claim agent's graph, for each claim to compile with its own saver."""
    model_with_tools = with_retries(model.bind_tools(tools.CLAIM_TOOLS))

    def screen(state: ClaimState, config: RunnableConfig) -> dict[str, Any]:
        """Have the security check read the claim, and record each of its calls."""
        brief = api.get_screening()
        # The schema is JSON, since a class would lose an unreadable answer's cost.
        checker = new_model(brief["model"], brief["effort"]).with_structured_output(
            screening.Screening.model_json_schema(),
            method="json_schema",
            strict=True,
            include_raw=True,
        )

        def record_check(usage: api.Json, found: screening.Screening | None) -> None:
            """Record one call, and what the check found once it can be read."""
            content = found.model_dump_json() if found else ""
            taken = [step(config, "check", "", content)] if found else []
            record_call(usage, taken)

        claim = tools.read_claim(state["claim_id"])
        with spending_refusals():
            found = screening.screen(
                with_retries(checker), brief["instructions"], claim, record_check
            )
        return {
            "instructions_found": found.reason if found.instructions_found else None
        }

    def agent(state: ClaimState, config: RunnableConfig) -> dict[str, Any]:
        """Call the model with the conversation so far, and record its reply."""
        calls = sum(isinstance(message, AIMessage) for message in state["messages"])
        if calls >= MODEL_CALL_LIMIT:
            raise RuntimeError(f"The agent reached its limit of {calls} model calls")
        with spending_refusals():
            reply = model_with_tools.invoke(state["messages"])
        record_reply(reply, config)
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
    builder.add_node("screen", screen)
    builder.add_node("refer", refer)
    builder.add_node("agent", agent)
    builder.add_node("tools", run_tools)
    builder.add_node("check", check)
    builder.add_node("approval", approval)
    builder.add_node("pay", pay)
    builder.add_edge(START, "screen")
    builder.add_conditional_edges("screen", after_screen, ["refer", "agent"])
    builder.add_edge("refer", END)
    builder.add_conditional_edges("agent", after_agent, ["tools", END])
    builder.add_conditional_edges("tools", after_tools, ["check", "agent"])
    builder.add_conditional_edges(
        "check", after_check, ["agent", "approval", "pay", END]
    )
    builder.add_edge("approval", "pay")
    builder.add_edge("pay", END)
    return builder


def connection_pool() -> Connections:
    """Make the pool that every claim's checkpointer shares, not yet open."""
    pool = ConnectionPool(
        os.environ["DATABASE_URL"],
        min_size=0,
        max_size=MAX_CONNECTIONS,
        max_idle=IDLE_SECONDS,
        open=False,
        kwargs={
            "autocommit": True,
            "prepare_threshold": 0,
            "row_factory": dict_row,
            "options": f"-c search_path={SCHEMA}",
        },
    )
    return cast(Connections, pool)


@contextmanager
def open_checkpoints() -> Iterator[Connections]:
    """Open the pool on Supabase, with the checkpointer's tables in our schema."""
    with connection_pool() as pool:
        with pool.connection() as connection:
            connection.execute(f"CREATE SCHEMA IF NOT EXISTS {SCHEMA}")
        PostgresSaver(pool).setup()
        yield pool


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
    """The claim agent: its model, where it saves its progress, and what watches it.

    Each claim is worked by the version of the agent that its run uses.

    Each claim run gets a saver of its own, because a saver holds a lock around every
    read and write. Each claim has a lock, so a dispatch and a sign-off never work
    the same claim at once.
    """

    new_model: NewModel
    new_saver: Callable[[], Saver]
    callbacks: list[BaseCallbackHandler]
    locks: dict[str, Lock] = field(default_factory=dict)

    def lock(self, claim_id: str) -> Lock:
        """Return the claim's lock, the same one every time."""
        return self.locks.setdefault(claim_id, Lock())

    def run_claim(self, claim_id: str, run: api.Json | None) -> bool:
        """Carry on a claim in progress or start a waiting one, in a run or none.

        Return whether the claim failed and went back to the queue for another try. A
        rate limit or a timeout is raised, for the caller to wait and carry on, and
        so is OutOfCredit, for the caller to stop. A claim that is already being
        worked is skipped.
        """
        lock = self.lock(claim_id)
        if not lock.acquire(blocking=False):
            print(f"{claim_id}: already being worked, so skipped", flush=True)
            return False
        try:
            claim = self.pick_up(claim_id)
            return claim is not None and self.work(claim, run)
        finally:
            lock.release()

    def pay_signed_off(self, claim_id: str) -> None:
        """Pay a claim if that is all it needs, once a dispatch has let go of it."""
        with self.lock(claim_id):
            claim = api.get_claim(claim_id)
            if claim["status"] == "in_progress" and claim["decision"]:
                self.work(claim, None)

    def pick_up(self, claim_id: str) -> api.Json | None:
        """Read a claim in progress, or start a waiting one on a thread of its own."""
        try:
            claim = api.get_claim(claim_id)
            if claim["status"] == "in_progress":
                return claim
            return api.start_claim(claim_id, thread_id=str(uuid.uuid4()))
        except api.Refused as refused:
            print(f"{refused.detail}, so there is nothing to do", flush=True)
            return None

    def work(self, claim: api.Json, run: api.Json | None) -> bool:
        """Run a claim's thread as far as it goes, print a line and settle a failure."""
        claim_id, thread_id = claim["claim_id"], claim["thread_id"]
        error = None
        work_id = api.start_work(claim_id, run["run_id"] if run else None)
        try:
            self.run_graph(claim, run, Work(work_id))
        except (ModelRateLimitError, ModelTimeoutError, OutOfCredit):
            raise
        except Exception as raised:  # One bad claim must never stop the run.
            error = f"{type(raised).__name__}: {raised}"[:300]
        finally:
            api.finish_work(work_id)
        claim = api.get_claim(claim_id)
        if claim["decision"]:
            after = f", after an error: {error}" if error else ""
            print(outcome(claim) + after, flush=True)
        else:
            reason = error or "the agent finished without recording a decision"
            claim = api.fail_claim(claim_id, thread_id, reason)
            print(failure(claim, reason), flush=True)
        if claim["evaluation_id"]:  # Nobody signs off a copy or carries it on.
            self.new_saver().delete_thread(thread_id)
        return claim["status"] == "waiting"

    def run_graph(self, claim: api.Json, run: api.Json | None, work: Work) -> None:
        """Run the graph on the claim's thread, traced in a session of its own."""
        claim_id, thread_id = claim["claim_id"], claim["thread_id"]
        metadata: api.Json = {"langfuse_session_id": f"{claim_id}-{thread_id}"}
        if run:
            metadata["langfuse_tags"] = run_tags(run)
        config: RunnableConfig = {
            "configurable": {"thread_id": thread_id},
            "callbacks": self.callbacks,
            "metadata": metadata,
        }
        version = api.get_version(run["version"]) if run else api.get_configuration()
        model = self.new_model(version["model"], version["effort"])
        graph = claim_graph(model, self.new_model).compile(
            checkpointer=self.new_saver()
        )
        saved = graph.get_state(config)
        if saved.created_at is None:
            given = first_input(claim, version["instructions"])
        else:
            given = Command(resume=claim["sign_off"]) if saved.interrupts else None
        # A clean context: under the dispatcher this would run as a child of its
        # worker, and Langfuse gives a session only to a top-level run.
        Context().run(graph.invoke, given, config, context=work, durability="sync")


def run_tags(run: api.Json) -> list[str]:
    """Return a run's tags in Langfuse, with its round's when the improver ran it."""
    tags = [f"{run['kind']}-{run['run_id']}"]
    return [*tags, f"round-{run['round_id']}"] if run["round_id"] else tags


def first_input(claim: api.Json, instructions: str) -> ClaimState:
    """Return what a new thread starts with: the instructions and the claim."""
    request = HumanMessage(f"Please decide {claim['claim_id']}.")
    return {
        "messages": [SystemMessage(instructions), request],
        "claim_id": claim["claim_id"],
        "instructions_found": None,
        "status": claim["status"],
        "decision": None,
        "payout": 0.0,
    }


@contextmanager
def open_claim_agent() -> Iterator[ClaimAgent]:
    """Open the claim agent on Supabase and Langfuse, for either entry point."""
    if not os.getenv(api.KEY):
        raise SystemExit(f"{api.KEY} is missing. Add it to .env, then start again")
    with open_checkpoints() as pool:
        yield ClaimAgent(
            new_model=make_model,
            new_saver=partial(PostgresSaver, pool),
            callbacks=tracing(),
        )
