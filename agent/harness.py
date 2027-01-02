"""The UnderCover Agent's harness: its model, its graph, and running it on a claim.

The claim agent is a LangGraph graph that works one claim, saving its progress
after every step. Its tools are in agent/tools.py, and what it does is recorded by
agent/steps.py.
"""

import json
import os
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import Context
from dataclasses import dataclass
from functools import partial
from importlib import import_module
from importlib.util import find_spec
from typing import Any, cast

import httpx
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
)
from langchain_core.runnables import Runnable, RunnableConfig
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.prebuilt import ToolNode
from langgraph.prebuilt.tool_node import ToolInvocationError
from langgraph.runtime import get_runtime
from langgraph.store.base import BaseStore
from langgraph.types import Command, RetryPolicy, interrupt
from openai import APIStatusError
from psycopg import Connection
from psycopg.rows import DictRow, dict_row
from psycopg_pool import ConnectionPool
from pydantic import SecretStr

from agent import api, memory, review, routes, screening, tools
from agent.state import ClaimState, Work
from agent.steps import record, record_reply, record_result, record_usage, step

SCHEMA = "undercover"
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_EFFORT = "default"
DEFAULT_IGNORED_PROVIDERS = "wafer"
MODEL_TIMEOUT = 120
# A long reply is under 2,000 tokens. A model that runs away writes until it is stopped.
DEFAULT_MAX_REPLY_TOKENS = 8000
MODEL_RETRIES = 3
BACKEND_RETRIES = 2
RETRY_DELAY = 1.0
MODEL_CALL_LIMIT = 30
SECURITY_CHECK = "Security check"  # Who made the check's decisions, and on what.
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


class OutOfCredit(Exception):
    """OpenRouter refused a call because a spending limit is used up."""


class ReplyTooLong(Exception):
    """A model's reply was cut off at the most tokens we allow."""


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
    others = (ModelRateLimitError, ModelTimeoutError, ReplyTooLong)
    return isinstance(error, PASSING_ERRORS + others)


def refuse_cut_off(reply: AIMessage) -> None:
    """Refuse a reply that was cut off, since what is left of it can't be trusted."""
    if reply.response_metadata.get("finish_reason") == "length":
        used = reply.response_metadata["token_usage"]["completion_tokens"]
        raise ReplyTooLong(
            f"The model's reply was cut off after {used} tokens. MAX_REPLY_TOKENS in"
            " .env sets the most"
        )


def ignored_providers() -> list[str]:
    """Return the OpenRouter providers to skip: OPENROUTER_IGNORE, or Wafer."""
    names = os.getenv("OPENROUTER_IGNORE", DEFAULT_IGNORED_PROVIDERS).split(",")
    return [name.strip() for name in names if name.strip()]


def max_reply_tokens() -> int:
    """Return the most tokens in a reply, with its reasoning: MAX_REPLY_TOKENS."""
    return int(os.getenv("MAX_REPLY_TOKENS") or DEFAULT_MAX_REPLY_TOKENS)


def make_model(name: str, effort: str, max_tokens: int) -> ChatOpenAI:
    """Return a model on OpenRouter at a reasoning effort, or at its own default."""
    ignore = ignored_providers()
    return ChatOpenAI(
        model=name,
        base_url=OPENROUTER_BASE_URL,
        api_key=SecretStr(os.environ["OPENROUTER_API_KEY"]),
        reasoning_effort=None if effort == DEFAULT_EFFORT else effort,
        timeout=MODEL_TIMEOUT,
        max_completion_tokens=max_tokens,
        extra_body={"provider": {"ignore": ignore}} if ignore else None,
    )


def tracing() -> list[BaseCallbackHandler]:
    """Return Langfuse's tracing, or none without its keys or its package."""
    if not os.getenv("LANGFUSE_PUBLIC_KEY") or not find_spec("langfuse"):
        return []
    # Imported only here, because the packages on Runtime leave Langfuse out, and a
    # laptop can run with those packages and Langfuse's keys.
    return [import_module("langfuse.langchain").CallbackHandler()]


def show_refusal(error: Exception) -> str:
    """Show the model a refusal or its own bad arguments; anything else is an error."""
    if isinstance(error, api.Refused):
        return tools.as_text(error.as_shown())
    if isinstance(error, ToolInvocationError):
        return tools.as_text({"detail": error.message, "refused_by": "tools"})
    raise error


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
        "decided_by": SECURITY_CHECK,
    }
    record(state, config, "tool_call", "record_decision", json.dumps(decision))
    decided = tools.claim_text(api.record_decision(state["claim_id"], **decision))
    record(state, config, "tool_result", "record_decision", decided)


def unread_note(claim: api.Json, messages: list[AnyMessage]) -> list[AnyMessage]:
    """Return the handler's note on a claim being worked again, until it is read."""
    if claim["status"] != "in_progress" or claim["decision"] or not claim["sent_back"]:
        return []
    note = review.latest_note(claim)
    return [] if any(message.id == note.id for message in messages) else [note]


def check(state: ClaimState) -> dict[str, Any]:
    """Read where the claim stands from the backend, which has the last word.

    A claim a handler sent back has no decision now, and its note goes to the model.
    """
    claim = api.get_claim(state["claim_id"])
    decision = claim["decision"] or {"decision": None, "payout": 0.0}
    return {
        "messages": unread_note(claim, state["messages"]),
        "status": claim["status"],
        "decision": decision["decision"],
        "payout": decision["payout"],
    }


def remember(state: ClaimState, config: RunnableConfig) -> None:
    """Save the claim and its decision to the customer's memory, when there is one."""
    store = get_runtime(Work).store
    if store is None:
        return
    if saved := memory.save(store, api.get_claim(state["claim_id"])):
        record(state, config, "memory_save", "", tools.as_text(saved))


def wait_for_sign_off(state: ClaimState) -> None:
    """Pause until a handler answers. The check that follows reads what they said."""
    interrupt({"claim_id": state["claim_id"], "payout": state["payout"]})


def pay(state: ClaimState, config: RunnableConfig) -> None:
    """Pay the claim; the backend pays it once, however often this runs.

    A handler signs it off instead if the Gateway's Policy refuses the payment, or if
    the approval limit fell since the decision.
    """
    claim_id, route = state["claim_id"], get_runtime(Work).context.route
    name, asked = tools.shown_name(tools.PAY, route), {"amount": state["payout"]}
    record(state, config, "tool_call", name, json.dumps(asked))
    try:
        paid = route.call_app(tools.PAY, {"claim_id": claim_id, **asked})
    except api.Refused as refused:
        if isinstance(refused, api.GatewayRefused):
            api.hold_payment(claim_id)
        elif api.get_claim(claim_id)["status"] != "waiting_for_sign_off":
            raise
        record(state, config, "refusal", name, tools.as_text(refused.as_shown()))
        return
    record(state, config, "tool_result", name, json.dumps(paid["payment"]))


def last_calls(state: ClaimState) -> list[str]:
    """Return the names of the tools the model last asked for."""
    replies = [m for m in state["messages"] if isinstance(m, AIMessage)]
    return [call["name"] for call in replies[-1].tool_calls]


def calls_made(state: ClaimState) -> int:
    """Count the model's calls since it was last asked to decide the claim."""
    kinds = [message.type for message in reversed(state["messages"])]
    return kinds[: kinds.index("human")].count("ai")


def after_agent(state: ClaimState) -> str:
    """Run the tools the model asked for, or stop when it asked for none."""
    return "tools" if last_calls(state) else END


def after_tools(state: ClaimState) -> str:
    """Check the claim after a decision, or go back to the model."""
    return "check" if "record_decision" in last_calls(state) else "agent"


def after_check(state: ClaimState) -> str:
    """Choose what a claim needs next, from where the backend says it stands."""
    answered_by_handler = state["status"] in ("waiting_for_sign_off", "sent_back")
    if answered_by_handler and state["can_pause"]:
        return "wait_for_sign_off"
    if state["decision"] is None:
        return "agent"
    unpaid = state["decision"] == "approve" and state["status"] == "in_progress"
    return "pay" if unpaid else "remember"


def with_retries(model: Runnable[Any, Any]) -> Runnable[Any, Any]:
    """Have a model try again after an error that may pass."""
    return model.with_retry(
        retry_if_exception_type=PASSING_ERRORS,
        stop_after_attempt=MODEL_RETRIES + 1,
        exponential_jitter_params={"initial": RETRY_DELAY, "jitter": RETRY_DELAY},
    )


def claim_graph(
    model: BaseChatModel, new_model: NewModel, remembers: bool
) -> ClaimGraph:
    """Build the claim agent's graph, for each claim to compile with its own saver.

    The model can search the customer's memory only on a graph that has a store.
    """
    given = [*tools.CLAIM_TOOLS, *([tools.search_memory] if remembers else [])]
    model_with_tools = with_retries(model.bind_tools(given))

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
            record_usage(usage, taken)

        claim = tools.claim_text(api.get_claim(state["claim_id"]))
        with spending_refusals():
            found = screening.screen(
                with_retries(checker), brief["instructions"], claim, record_check
            )
        return {
            "instructions_found": found.reason if found.instructions_found else None
        }

    def agent(state: ClaimState, config: RunnableConfig) -> dict[str, Any]:
        """Call the model with the conversation so far, and record its reply."""
        calls = calls_made(state)
        if calls >= MODEL_CALL_LIMIT:
            raise RuntimeError(f"The agent reached its limit of {calls} model calls")
        with spending_refusals():
            reply = model_with_tools.invoke(state["messages"])
        record_reply(reply, config)
        refuse_cut_off(reply)
        return {"messages": [reply]}

    run_tools = ToolNode(
        given,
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
    builder.add_node("pay", pay)
    builder.add_node("wait_for_sign_off", wait_for_sign_off)
    builder.add_node("remember", remember)
    builder.add_edge(START, "screen")
    builder.add_conditional_edges("screen", after_screen, ["refer", "agent"])
    builder.add_edge("refer", END)
    builder.add_conditional_edges("agent", after_agent, ["tools", END])
    builder.add_conditional_edges("tools", after_tools, ["check", "agent"])
    nexts = ["agent", "pay", "wait_for_sign_off", "remember"]
    builder.add_conditional_edges("check", after_check, nexts)
    builder.add_edge("pay", "check")
    builder.add_edge("wait_for_sign_off", "check")
    builder.add_edge("remember", END)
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
            "prepare_threshold": None,  # A transaction pooler can't keep them.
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
    if decision is None:
        return f"{claim['claim_id']}: sent back by a handler"
    if decision["decision"] != "approve":
        return f"{claim['claim_id']}: {decision['decision']}"
    if claim["payment"]:
        state = "paid"
    elif claim["status"] == "waiting_for_sign_off":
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
    """The claim agent: its model, what it saves its progress in, and what watches it.

    The store is its memory of each customer, or None when it has none.

    Each claim is worked by the version of the agent that its run uses.

    Each claim run gets a saver of its own, because a saver holds a lock around every
    read and write.
    """

    new_model: NewModel
    new_saver: Callable[[], Saver]
    callbacks: list[BaseCallbackHandler]
    store: BaseStore | None = None

    def run_claim(self, claim_id: str, run: api.Json | None) -> bool:
        """Carry on a claim in progress or start a waiting one, in a run or none.

        Return whether the claim failed and went back to the queue for another try. A
        rate limit, a timeout or Busy is raised, for the caller to wait and carry on,
        and so is OutOfCredit, for the caller to stop.
        """
        claim = self.pick_up(claim_id)
        return claim is not None and self.work(claim, run)

    def pick_up(self, claim_id: str) -> api.Json | None:
        """Read a claim in progress, take one sent back, or start a waiting one."""
        try:
            claim = api.get_claim(claim_id)
            if claim["held"]:
                raise api.Refused(f"Claim {claim_id} is already being worked on again")
            if claim["status"] == "in_progress":
                return claim
            if claim["status"] == "sent_back":
                return api.take_claim(claim_id, resumes=False)
            return api.start_claim(claim_id, thread_id=str(uuid.uuid4()))
        except api.Refused as refused:
            print(f"{refused.detail}, so there is nothing to do", flush=True)
            return None

    def take_answer(self, claim_id: str) -> api.Json:
        """Return a paused claim that a handler has answered, or refuse with why not."""
        claim = api.get_claim(claim_id)
        paused = claim["thread_id"] and self.open_thread(claim, None).is_paused()
        if not paused:
            raise api.Refused(f"Claim {claim_id} isn't paused")
        if claim["status"] == "sent_back":
            return api.take_claim(claim_id, resumes=True)
        if claim["status"] != "decided":
            raise api.Refused(f"No handler has answered on claim {claim_id} yet")
        return claim

    def work(self, claim: api.Json, run: api.Json | None) -> bool:
        """Run a claim's thread as far as it goes, print a line and settle a failure."""
        claim_id, thread_id = claim["claim_id"], claim["thread_id"]
        error, paused = None, False
        # Before the try: with no AWS credentials, no claim could be worked.
        route = routes.choose()
        work_id = api.start_work(claim_id, run["run_id"] if run else None)
        try:
            paused = self.open_thread(claim, run).run(Work(work_id, route))
        except (ModelRateLimitError, ModelTimeoutError, api.Busy, OutOfCredit):
            raise
        except Exception as raised:  # One bad claim must never stop the run.
            error = f"{type(raised).__name__}: {raised}"[:300]
        finally:
            api.finish_work(work_id)
        claim = api.get_claim(claim_id)
        if claim["decision"] or paused:
            after = f", after an error: {error}" if error else ""
            print(outcome(claim) + after, flush=True)
        else:
            reason = error or "the agent finished without recording a decision"
            claim = api.fail_claim(claim_id, thread_id, reason)
            print(failure(claim, reason), flush=True)
        if claim["evaluation_id"]:  # Nobody carries a copy on.
            self.new_saver().delete_thread(thread_id)
        return claim["status"] == "waiting"

    def open_thread(self, claim: api.Json, run: api.Json | None) -> "ClaimThread":
        """Put a claim's thread on the graph, for the version its run or we use now."""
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
        # An evaluation mustn't depend on memory, nor its copies add to it.
        store = None if claim["evaluation_id"] else self.store
        graph = claim_graph(model, self.new_model, remembers=store is not None).compile(
            checkpointer=self.new_saver(), store=store
        )
        return ClaimThread(graph, config, first_input(claim, version))


@dataclass(frozen=True)
class ClaimThread:
    """One claim's thread on the graph: where it stands, and running it on."""

    graph: CompiledStateGraph[Any, Any, Any, Any]
    config: RunnableConfig
    start: ClaimState

    def is_paused(self) -> bool:
        """Say whether the thread waits for a handler's answer."""
        return bool(self.graph.get_state(self.config).interrupts)

    def run(self, work: Work) -> bool:
        """Run the thread from where it stands, and say whether it paused."""
        saved = self.graph.get_state(self.config)
        given: Any = None
        if saved.interrupts:
            given = Command(resume=True)
        elif saved.created_at is None:
            given = self.start
        # A clean context: under the dispatcher this would run as a child of its
        # worker, and Langfuse gives a session only to a top-level run.
        result = Context().run(
            self.graph.invoke, given, self.config, context=work, durability="sync"
        )
        return "__interrupt__" in result


def run_tags(run: api.Json) -> list[str]:
    """Return a run's tags in Langfuse, with its round's when the improver ran it."""
    tags = [f"{run['kind']}-{run['run_id']}"]
    return [*tags, f"round-{run['round_id']}"] if run["round_id"] else tags


def first_input(claim: api.Json, version: api.Json) -> ClaimState:
    """Return what a new thread starts with: a version's instructions and the claim.

    A claim that failed after a handler sent it back starts with their note as well.
    """
    request = HumanMessage(f"Please decide {claim['claim_id']}.")
    notes = [review.latest_note(claim)] if claim["sent_back"] else []
    return {
        "messages": [SystemMessage(version["instructions"]), request, *notes],
        "claim_id": claim["claim_id"],
        "policy_id": claim["policy_id"],
        "customer_id": claim["customer_id"],
        "version": version["version"],
        "can_pause": claim["evaluation_id"] is None,
        "instructions_found": None,
        "status": claim["status"],
        "decision": None,
        "payout": 0.0,
    }


@contextmanager
def open_claim_agent() -> Iterator[ClaimAgent]:
    """Open the claim agent on Supabase and Langfuse, for either entry point."""
    api.key()
    with open_checkpoints() as pool:
        yield ClaimAgent(
            new_model=partial(make_model, max_tokens=max_reply_tokens()),
            new_saver=partial(PostgresSaver, pool),
            callbacks=tracing(),
            store=memory.open_store(),
        )
