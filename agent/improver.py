"""The improver: an agent that improves the claim agent, one round at a time.

It proposes, a handler approves and the backend decides. Its four tools reach only
the round it works on, and it saves nothing itself.
"""

import json
import re
from collections.abc import Callable, Sequence
from contextvars import Context
from dataclasses import dataclass
from typing import Any, cast

from langchain.agents import create_agent
from langchain.agents.middleware import (
    AgentMiddleware,
    AgentState,
    HumanInTheLoopMiddleware,
    ModelCallLimitMiddleware,
    ModelRequest,
    ModelResponse,
    ModelRetryMiddleware,
    ToolCallRequest,
    ToolErrorMiddleware,
    before_model,
    wrap_model_call,
)
from langchain.tools import ToolRuntime
from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool
from langgraph.runtime import Runtime
from langgraph.types import Command
from pydantic import SkipValidation

from agent import api, dispatcher, harness, improver_api

MODEL_CALL_LIMIT = 30
MODEL_RETRIES = 3
RETRY_DELAY = 1.0
# It writes the instructions out in full, which takes longer than deciding a claim.
MODEL_TIMEOUT = 300
CLAIM_ID = re.compile(r"\bCLM-\d+")
TOLD = "Please carry out one round of your recipe."
# What a handler needs to see in each proposal. A model can leave any of it out.
NEEDED = {
    "propose_change": ("instructions", "model", "reasoning_effort", "reason"),
    "propose_recipe": ("recipe", "reason"),
}


@dataclass(frozen=True)
class RoundAtWork:
    """What a stretch of the improver's work runs with, which isn't saved."""

    round_id: int
    models: list[api.Json]
    claims: SkipValidation[harness.ClaimAgent]


Working = ToolRuntime[RoundAtWork, AgentState[Any]]


def succeeded(messages: Sequence[AnyMessage], name: str) -> bool:
    """Say whether a tool has already done its job in this round."""
    return any(
        isinstance(message, ToolMessage)
        and message.name == name
        and message.status == "success"
        for message in messages
    )


def problem(
    call: api.Json, messages: Sequence[AnyMessage], models: Sequence[api.Json]
) -> str | None:
    """Say what is wrong with a proposal, or None when a handler should see it.

    It looks only at the call, the conversation and the round's own list of models.
    None of them change while a proposal waits, and they mustn't: this is asked again
    when the round carries on, and a new answer would let a rejected proposal run.
    """
    name, args = call["name"], call["args"]
    if succeeded(messages, name):
        return f"This round's {name} was already approved, and a round has only one"
    for needed in NEEDED[name]:
        if not str(args.get(needed) or "").strip():
            return f"The proposal has no {needed}. Propose it again in full"
    if name == "propose_recipe":
        untested = succeeded(messages, "propose_change") and not succeeded(
            messages, "run_evaluation"
        )
        return "Run the new version's evaluation first" if untested else None
    model, effort = args["model"], args["reasoning_effort"]
    if not any(m["model"] == model and effort in m["efforts"] for m in models):
        return f"{model} at {effort} isn't allowed. Choose from the models allowed"
    named = CLAIM_ID.search(args["instructions"])
    return f"The instructions name a claim, {named[0]}" if named else None


def for_a_handler(request: ToolCallRequest) -> bool:
    """Say whether a proposal waits for a handler, or goes straight back."""
    at_work = cast(Working, request.runtime).context
    call = dict(request.tool_call)
    return not problem(call, request.state["messages"], at_work.models)


def refuse_problem(runtime: Working, name: str, args: api.Json) -> None:
    """Refuse a proposal that no handler was asked about."""
    call = {"name": name, "args": args}
    if wrong := problem(call, runtime.state["messages"], runtime.context.models):
        raise api.Refused(wrong)


@tool
def read_results(runtime: Working) -> str:
    """Read the current version, its scores, its mistakes and weakest explanations on
    the evaluation set, the earlier rounds, the objectives, the spending left and the
    models allowed."""
    return json.dumps(improver_api.read_results(runtime.context.round_id), indent=2)


@tool(parse_docstring=True)
def propose_change(
    instructions: str, model: str, reasoning_effort: str, reason: str, runtime: Working
) -> str:
    """Propose a new version of the claim agent's configuration. A handler reviews it.

    Args:
        instructions: The claim agent's complete instructions
        model: One of the models allowed
        reasoning_effort: A reasoning effort allowed for that model
        reason: Why this change should improve the scores
    """
    args = {"instructions": instructions, "model": model, "reason": reason}
    refuse_problem(
        runtime, "propose_change", args | {"reasoning_effort": reasoning_effort}
    )
    version = improver_api.get_brief(runtime.context.round_id)["version"]
    return f"Approved and saved as version {version}. Run its evaluation next."


@tool
def run_evaluation(runtime: Working) -> str:
    """Run the new version once on the evaluation set and twice on the held-out set.
    Our rule then keeps it or rolls it back."""
    at_work = runtime.context
    run_evaluations(at_work.round_id, at_work.claims)
    verdict = improver_api.settle(at_work.round_id)
    said = "Kept" if verdict["kept"] else "Rolled back"
    return f"{said} version {verdict['version']}.\n{json.dumps(verdict, indent=2)}"


@tool(parse_docstring=True)
def propose_recipe(recipe: str, reason: str, runtime: Working) -> str:
    """Propose a new version of your recipe for improving the claim agent. A handler
    reviews it.

    Args:
        recipe: The complete new recipe
        reason: What this round showed, and why the new recipe should do better
    """
    refuse_problem(runtime, "propose_recipe", {"recipe": recipe, "reason": reason})
    return "Approved and saved. The next round follows it. This round is complete."


TOOLS = [read_results, propose_change, run_evaluation, propose_recipe]


def run_evaluations(round_id: int, claims: harness.ClaimAgent) -> None:
    """Run each evaluation the round needs next, for as long as the backend has one."""
    while run := improver_api.start_evaluation(round_id):
        # A clean context: under the improver, the dispatcher's graph would save its
        # own progress into the improver's thread.
        Context().run(dispatcher.work_run, run, claims)


@before_model(can_jump_to=["end"])
def end_when_over(
    state: AgentState[Any], runtime: Runtime[RoundAtWork]
) -> dict[str, Any] | None:
    """End the improver's turn once its round was stopped or has spent its limit."""
    may_go_on = improver_api.get_brief(runtime.context.round_id)["may_go_on"]
    return None if may_go_on else {"jump_to": "end"}


@wrap_model_call
def record_call(
    request: ModelRequest[RoundAtWork],
    handler: Callable[[ModelRequest[RoundAtWork]], ModelResponse[Any]],
) -> ModelResponse[Any]:
    """Call the model for one tool at most, and record what the call cost."""
    asked = request.override(
        model_settings={"parallel_tool_calls": False, "timeout": MODEL_TIMEOUT}
    )
    with harness.spending_refusals():
        response = handler(asked)
    for reply in response.result:
        if isinstance(reply, AIMessage):
            usage = reply.response_metadata["token_usage"]
            improver_api.add_call(
                request.runtime.context.round_id,
                usage["prompt_tokens"],
                usage["completion_tokens"],
                usage["cost"],
            )
            harness.refuse_cut_off(reply)
    return response


def show_refusal(error: Exception, _: ToolCallRequest) -> str | None:
    """Show the improver why the backend or a check refused; else it is an error."""
    return str(error.detail) if isinstance(error, api.Refused) else None


def middleware() -> list[AgentMiddleware[Any, Any, Any]]:
    """Return what surrounds the improver's model calls and tools, outermost first."""
    waits: Any = {"allowed_decisions": ["approve", "reject"], "when": for_a_handler}
    return [
        ModelCallLimitMiddleware(thread_limit=MODEL_CALL_LIMIT),
        end_when_over,
        ModelRetryMiddleware(
            max_retries=MODEL_RETRIES,
            retry_on=harness.may_pass,
            on_failure="error",
            initial_delay=RETRY_DELAY,
        ),
        record_call,
        HumanInTheLoopMiddleware({"propose_change": waits, "propose_recipe": waits}),
        ToolErrorMiddleware(show_refusal),
    ]


def as_proposal(asked: api.Json) -> api.Json:
    """Turn the tool call that waits for a handler into the backend's proposal."""
    args = asked["args"]
    if asked["name"] == "propose_recipe":
        return {"kind": "recipe", "recipe": args["recipe"], "reason": args["reason"]}
    return {
        "kind": "change",
        "instructions": args["instructions"],
        "model": args["model"],
        "effort": args["reasoning_effort"],
        "reason": args["reason"],
    }


@dataclass(frozen=True)
class Improver:
    """The improver, on the claim agent's models, savers and tracing."""

    claims: harness.ClaimAgent

    def begin(self, round_id: int) -> None:
        """Work a new round until it waits for a handler or ends."""
        run_evaluations(round_id, self.claims)
        self.work(round_id, {"messages": [HumanMessage(TOLD)]})

    def carry_on(self, round_id: int, approved: bool, reason: str | None) -> None:
        """Work a round on from a handler's answer, which the backend has recorded."""
        answer = {"type": "approve"}
        if not approved:
            answer = {"type": "reject", "message": reason}
        self.work(round_id, Command(resume={"decisions": [answer]}))

    def work(self, round_id: int, given: Any) -> None:
        """Run the improver as far as it goes, then record what it waits for."""
        result = self.run(round_id, given)
        waiting = result.get("__interrupt__")
        if waiting:
            [asked] = waiting[0].value["action_requests"]
            improver_api.add_proposal(round_id, as_proposal(asked))
        else:
            improver_api.finish_round(round_id)

    def run(self, round_id: int, given: Any) -> api.Json:
        """Run the improver's agent on the round's thread, traced in one session."""
        brief = improver_api.get_brief(round_id)
        agent = create_agent(
            model=self.claims.new_model(brief["model"], brief["effort"]),
            tools=TOOLS,
            system_prompt=brief["instructions"],
            middleware=middleware(),
            context_schema=RoundAtWork,
            checkpointer=self.claims.new_saver(),
        )
        config: RunnableConfig = {
            "configurable": {"thread_id": brief["thread_id"]},
            "callbacks": self.claims.callbacks,
            "run_name": f"Improver round {round_id}",
            "metadata": {"langfuse_session_id": f"Improvement round {round_id}"},
        }
        at_work = RoundAtWork(round_id, brief["models"], self.claims)
        return agent.invoke(given, config, context=at_work, durability="sync")
