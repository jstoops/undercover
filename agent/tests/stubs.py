"""Stub models for the agent's tests, which never call a real model."""

import contextlib
import io
import re
from typing import Any

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.language_models import BaseChatModel
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.checkpoint.memory import InMemorySaver

from agent import harness

REASON = "The delay was over the waiting period. The receipts total $420.00."


def metered(result, tokens_in=100, tokens_out=20, cost=0.001):
    """Give a reply the usage OpenRouter reports, unless its script set one."""
    usage = {"prompt_tokens": tokens_in, "completion_tokens": tokens_out, "cost": cost}
    for generation in result.generations:
        generation.message.response_metadata.setdefault("token_usage", usage)
    return result


class StubModel(GenericFakeChatModel):
    """A chat model that gives scripted replies in place of a real model."""

    errors: list[Any] = []
    seen: list[Any] = []

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, *args, **kwargs):
        self.seen.append(messages)
        if self.errors:
            raise self.errors.pop(0)
        return metered(super()._generate(messages, *args, **kwargs))


def script(*replies, errors=()):
    """A stub that raises each of the errors in turn, then gives the replies."""
    return StubModel(messages=iter(replies), errors=list(errors))


class Trace(BaseCallbackHandler):
    """Stands in for Langfuse, which takes a session from top-level runs alone."""

    def __init__(self):
        self.sessions = {}

    def on_chain_start(
        self, serialized, inputs, *, parent_run_id=None, metadata=None, **kwargs
    ):
        if parent_run_id is None:
            found = metadata or {}
            tags = found.get("langfuse_tags")
            self.sessions[found.get("langfuse_session_id")] = tags


def claim_agent(model, saver=None, callbacks=()):
    """The claim agent on a stub model; two with one saver are two processes."""
    kept = saver or InMemorySaver()
    return harness.ClaimAgent(
        graph=harness.claim_graph(model),
        new_saver=lambda: kept,
        model="stub",
        effort="low",
        callbacks=list(callbacks),
    )


def work_claim(claim_id, claims):
    """Work one claim outside a run, and return the line it prints."""
    printed = io.StringIO()
    with contextlib.redirect_stdout(printed):
        claims.run_claim(claim_id, None)
    return printed.getvalue().rstrip("\n")


def calls(name, args, call_id):
    return AIMessage(
        content="", tool_calls=[{"name": name, "args": args, "id": call_id}]
    )


def decision(claim_id, kind, payout):
    return {
        "claim_id": claim_id,
        "decision": kind,
        "payout": payout,
        "reason": REASON,
        "policy_section": "Section 3, Trip Delay",
    }


class ClaimStub(BaseChatModel):
    """A claim agent's model that decides each claim as scripted, an action a try.

    An action is an exception to raise or a (decision, payout) pair to record.
    """

    actions: dict[str, list[Any]]

    @property
    def _llm_type(self) -> str:
        return "claim-stub"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, *args, **kwargs):
        last = messages[-1]
        if isinstance(last, ToolMessage):
            reply = AIMessage(content="Done.")
        else:
            claim_id = re.findall(r"CLM-\d+", last.text)[0]
            action = self.actions[claim_id].pop(0)
            if isinstance(action, Exception):
                raise action
            reply = calls("decide_claim", decision(claim_id, *action), "decide")
        return metered(ChatResult(generations=[ChatGeneration(message=reply)]))
